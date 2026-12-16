# Bracex

## Overview

Bracex is a brace expanding library (à la Bash) for Python. Brace expanding is used to generate arbitrary strings.


```shell-session
$ echo {{a,b},c}d
ad bd cd
```

Bracex adds this ability to Python:

```py play
bracex.expand(r'file-{1,2,3}.txt')
```

and as a command:

```shell-session
$ python3 -m bracex -0 "base/{a,b}/{1..2}" | xargs -0 mkdir -p
$ tree base/
base/
├── a
│   ├── 1
│   └── 2
└── b
    ├── 1
    └── 2
```

-   **Why Bracex over other solutions?**

    Bracex actually follows pretty closely to how Bash processes braces. It is not a 1:1 implementation of how Bash
    handles braces, but generally, it follows very closely. Almost all of the test cases are run through Bash first,
    then our implementation is compared against the results Bash gives. There are a few cases where we have purposely
    deviated. For instance, we are not handling Bash's command line inputs, so we are not giving special meaning to back
    ticks and quotes at this time.

    On the command line Bracex can handle more expansions than Bash itself.

More Examples:

```py play
bracex.expand(r'-v{,,}')
```

Nested braces:

```py play
bracex.expand(r'file-{{a,b},c}d.txt')
```

Numerical sequences:

```py play
bracex.expand(r'file{0..3}.txt')
```

```py play
bracex.expand(r'file{0..6..2}.txt')
```

```py play
bracex.expand(r'file{00..10..5}.jpg')
```

Alphabetic sequences:

```py play
bracex.expand(r'file{A..D}.txt')
```

```py play
bracex.expand(r'file{A..G..2}.txt')
```

Allows escaping:

```py play
bracex.expand(r'file\{00..10..5}.jpg')
```

```py play
bracex.expand(r'file\{00..10..5}.jpg', keep_escapes=True)
```

Bracex will **not** expand `${...}`, or any braces inside it, as Bash doesn't:

```py play
bracex.expand(r'file${a,b,c}.jpg')
```

## Install

```shell-session
$ pip install bracex
```

## API

### `expand()`

```py3
def expand(string, keep_escapes=False, limit=1000):
```

`expand` accepts a string and returns a list of expanded strings. If expansions are all empty, an empty array will be
returned. If it is desired to always at least have an empty string, `return_empty` can be enabled to always return
at least `[""]`.

> [!note] 3.0 Change in Behavior
> Prior to 3.0, `expand` always returned at least `[""]`, even if all expansions were empty. Now `return_empty` must be
> enabled to restore this behavior.

By default, escapes will be resolved and the backslashes reduced accordingly, but `keep_escapes` will process
the escapes without stripping them out.

By default, brace expansion growth is limited to `1000`. This limit can be configured via the `limit` option. If you
would like to remove the limit option, you simply set `limit` to `0`.

The limit is checked while the pattern is parsed, so the exception is raised before any results are returned. Empty
expansions count toward the limit even though they are not returned: `{,}{,}` counts as four expansions. An empty slot
can still produce a result when it is paired with something else, as in `x{,}`, and empty combinations have to be
generated before they can be discarded.

### `iexpand()`

```py3
def iexpand(string, keep_escapes=False, limit=1000):
```

`iexpand` is just like `expand` except it returns a generator.

## Command line interface

```shell-session
$ python3 -m bracex --help
usage: python -mbracex [-h] [--terminator STR | -0] [--version] expression

Expands a bash-style brace expression, and outputs each expansion.

positional arguments:
  expression            Brace expression to expand

optional arguments:
  -h, --help            show this help message and exit
  --terminator STR, -t STR
                        Terminate each expansion with string STR (default: \n)
  -0                    Terminate each expansion with a NUL character
  --version             show program's version number and exit
```
