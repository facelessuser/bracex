"""Test command module and argument handling."""
import errno
import os
import subprocess
import sys
import pytest
from bracex.__main__ import _is_closed_pipe, _run_cli, main
from bracex import __version__


def test_expand_with_default_terminator(capsys):
    """Test that by default one expansion is printed per line."""
    with pytest.raises(SystemExit) as exinfo:
        main(['{a..c}'])
    capture = capsys.readouterr()
    assert capture.out == "a\nb\nc\n"
    assert capture.err == ""
    assert exinfo.value.code == 0


def test_expand_with_spaces(capsys):
    """Test that expansions can be space terminated."""
    with pytest.raises(SystemExit) as exinfo:
        main(['-t', ' ', '{a..c}'])
    capture = capsys.readouterr()
    assert capture.out == "a b c "
    assert capture.err == ""
    assert exinfo.value.code == 0


def test_expand_with_empty_terminators(capsys):
    """Test that expansions can be terminated by an empty string."""
    with pytest.raises(SystemExit) as exinfo:
        main(['-t', '', '{a..c}'])
    capture = capsys.readouterr()
    assert capture.out == "abc"
    assert capture.err == ""
    assert exinfo.value.code == 0


def test_expand_with_nul_terminators(capsys):
    """Test that expansions can be terminated by a NUL character."""
    with pytest.raises(SystemExit) as exinfo:
        main(['-0', '{a..c}'])
    capture = capsys.readouterr()
    assert capture.out == "a\x00b\x00c\x00"
    assert capture.err == ""
    assert exinfo.value.code == 0


def test_terminator_arguments_are_mutually_exclusive(capsys):
    """Test that contradicting terminators raise an error."""
    with pytest.raises(SystemExit) as exinfo:
        main(['-0', '--terminator', ' ', '{a..c}'])

    capture = capsys.readouterr()
    assert capture.out == ""
    assert capture.err.find("error: argument --terminator/-t: not allowed with argument -0") > 0
    assert exinfo.value.code > 0


def test_help(capsys):
    """Test that help is available."""
    with pytest.raises(SystemExit) as exinfo:
        main(['--help'])
    capture = capsys.readouterr()
    assert capture.out.startswith("usage:")
    assert capture.err == ""
    assert exinfo.value.code == 0


def test_version(capsys):
    """Test that the version is available."""
    with pytest.raises(SystemExit) as exinfo:
        main(['--version'])
    capture = capsys.readouterr()
    assert capture.out == f"{__version__}\n"
    assert capture.err == ""
    assert exinfo.value.code == 0


def test_no_args_is_considered_an_error(capsys):
    """Test that an error is reported when no expression is provided."""
    with pytest.raises(SystemExit) as exinfo:
        main([])
    capture = capsys.readouterr()
    assert capture.out == ""
    assert capture.err.endswith("error: the following arguments are required: expression\n")
    assert exinfo.value.code > 0


def test_excess_args_is_considered_an_error(capsys):
    """Test that an error is reported when too many arguments are provided."""
    with pytest.raises(SystemExit) as exinfo:
        main(['{a,b,c}', '{1..3}'])
    capture = capsys.readouterr()
    assert capture.out == ""
    assert capture.err.find("error: unrecognized arguments") > 0
    assert exinfo.value.code > 0


@pytest.mark.parametrize('args', [
    ('frame-{1..3}.txt',),
    ('frame-{1..3000}.txt',),
    ('--version',),
])
def test_cli_closed_stdout_pipe(args):
    """Stop quietly when the output pipe has no reader, even if output was buffered."""

    reader, writer = os.pipe()
    os.close(reader)
    try:
        result = subprocess.run(
            [sys.executable, '-m', 'bracex', *args],
            stdout=writer,
            stderr=subprocess.PIPE,
            check=False,
            timeout=5
        )
    finally:
        os.close(writer)
    assert result.returncode == 1
    assert result.stderr == b''


@pytest.mark.skipif(os.name != 'posix', reason='requires closing stdout from a POSIX shell')
@pytest.mark.parametrize(('args', 'code'), [
    (('frame-{1..3}.txt',), 0),
    (('--version',), 0),
    ((), 2),
])
def test_cli_without_stdout(args, code):
    """Keep the normal exit status when the process starts with stdout closed."""

    result = subprocess.run(
        ['sh', '-c', 'exec "$@" 1>&-', 'sh', sys.executable, '-m', 'bracex', *args],
        stderr=subprocess.PIPE,
        check=False,
        timeout=5
    )
    assert result.returncode == code
    assert b'AttributeError' not in result.stderr
    if code == 2:
        assert b'the following arguments are required: expression' in result.stderr



def test_windows_closed_pipe_error(monkeypatch, tmp_path):
    """Only treat Windows invalid argument errors on a pipe as closed pipe errors."""

    reader, writer = os.pipe()
    try:
        with (tmp_path / 'output.txt').open('wb') as output:
            with monkeypatch.context() as patch:
                patch.setattr(sys, 'platform', 'win32')
                invalid_argument = OSError(errno.EINVAL, 'Invalid argument')
                is_pipe = _is_closed_pipe(invalid_argument, writer)
                is_file = _is_closed_pipe(invalid_argument, output.fileno())
                is_disk_full = _is_closed_pipe(OSError(errno.ENOSPC, 'No space left'), writer)
    finally:
        os.close(reader)
        os.close(writer)

    assert is_pipe
    assert not is_file
    assert not is_disk_full



def test_cli_redirects_broken_pipe_after_flushing(monkeypatch):
    """Redirect buffered output so a second flush does not fail at shutdown."""

    reader, writer = os.pipe()
    os.close(reader)
    with os.fdopen(writer, 'w') as stdout:
        with monkeypatch.context() as patch:
            patch.setattr(sys, 'stdout', stdout)
            patch.setattr(sys, 'argv', ['bracex', 'frame-{1..3}.txt'])
            with pytest.raises(SystemExit) as exinfo:
                _run_cli()
        stdout.flush()

    assert exinfo.value.code == 1
