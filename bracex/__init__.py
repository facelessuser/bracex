"""
A Bash like brace expander.

Licensed under MIT
Copyright (c) 2018 - 2020 Isaac Muse <isaacmuse@gmail.com>

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated
documentation files (the "Software"), to deal in the Software without restriction, including without limitation
the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software,
and to permit persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions
of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED
TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL
THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF
CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS
IN THE SOFTWARE.
"""
from __future__ import annotations
import itertools
import math
import re
from typing import Iterator, Pattern, Match, Iterable, AnyStr, Any
from . import __meta__

__all__ = ('expand', 'iexpand')

__version__ = __meta__.__version__
__version_info__ = __meta__.__version_info__

_alpha = [chr(x) if x != 0x5c else '' for x in range(ord('A'), ord('z') + 1)]
_nalpha = list(reversed(_alpha))

RE_INT_ITER = re.compile(
    r'([-+]?((?:0(?=\d))*+)\d++)\.{2}([-+]?((?:0(?=\d))*+)\d++)(?:\.{2}[-+]?(((?:0(?=\d))*+)\d++))?(?=\})', re.ASCII
)
RE_CHR_ITER = re.compile(r'([A-Za-z])\.{2}([A-Za-z])(?:\.{2}[-+]?(((?:0(?=\d))*+)\d++))?(?=\})', re.ASCII)
RE_SEQ_SEP = re.compile(r'\.(?!\})')
RE_SEQ_TERM = re.compile(r'(?:[-+]?\d|[A-Za-z]\.)', re.ASCII)
RE_SEQ_TERM_END = re.compile(r'(?:[-+]?\d|[A-Za-z][.}])', re.ASCII)

DEFAULT_LIMIT = 1000

MAX_NEG_INT_64 = -2 ** 63
MAX_INT_64 = abs(MAX_NEG_INT_64 + 1)


def int64(string: str) -> int:
    """Convert string to 64-bit integer."""

    integer = int(string)
    if integer < MAX_NEG_INT_64 or integer > MAX_INT_64:
        raise ValueError('Value is larger than the signed 64-bit storage type')
    return integer


class Sentinel(str):
    """A sentinel string value."""


EMPTY = Sentinel('')


class ExpansionLimitException(Exception):
    """Brace expansion limit exception."""


def expand(
    string: AnyStr,
    keep_escapes: bool = False,
    limit: int = DEFAULT_LIMIT,
    return_empty: bool = False
) -> list[AnyStr]:
    """Expand braces."""

    return list(iexpand(string, keep_escapes, limit, return_empty))


def iexpand(
    string: AnyStr,
    keep_escapes: bool = False,
    limit: int = DEFAULT_LIMIT,
    return_empty: bool = False
) -> Iterator[AnyStr]:
    """Expand braces and return an iterator."""

    if isinstance(string, bytes):
        for entry in ExpandBrace(keep_escapes, limit, return_empty).expand(string.decode('latin-1')):
            yield entry.encode('latin-1')
    else:
        for entry in ExpandBrace(keep_escapes, limit, return_empty).expand(string):
            yield entry


class StringIter:
    """Preprocess replace tokens."""

    def __init__(self, string: str, parent: StringIter | None = None, start: int = 0) -> None:
        """
        Initialize.

        If `string` is a piece of the string in `parent`, beginning at `start`, the parent's tables are shared.
        """

        self._string = string
        self._index = 0
        self._last_seq = string.rfind('..')
        # Where this string begins in the string that the tables were built for.
        self.offset: int = parent.offset + start if parent else 0
        self._scan_table: tuple[list[int], list[int], list[int]] | None = parent.scan_table if parent else None
        self._seq_table: list[int] | None = parent.seq_table if parent else None

    def __iter__(self) -> "StringIter":  # pragma: no cover
        """Iterate."""

        return self

    def __next__(self) -> str:
        """Python 3 iterator compatible next."""

        return self.iternext()

    def match(self, pattern: Pattern[str]) -> Match[str] | None:
        """Perform regex match at index."""

        m = pattern.match(self._string, self._index)
        if m:
            self._index = m.end()
        return m

    @property
    def index(self) -> int:
        """Get current index."""

        return self._index

    @property
    def last_seq(self) -> int:
        """Get the index of the last `..`, or -1 if there are none."""

        return self._last_seq

    @property
    def scan_table(self) -> tuple[list[int], list[int], list[int]]:
        """
        Get, for every index, the first top level separator, comma, and `}` from that index on (or -1 if none).

        Top level means not inside a `{` or `${` group that starts at or after the index. Such a group is skipped
        as a whole, and if it is never closed, nothing after it is at the top level. A separator is a comma or a
        `..` that is not directly followed by `}`.

        The tables are built once in linear time, so looking ahead from any `{` costs the same no matter how long
        the rest of the pattern is.
        """

        if self._scan_table is None:
            string = self._string
            size = len(string)

            # Find the `}` that closes each `{` and `${` (stored at the index of `{` or `$`).
            close = [-1] * size
            stack: list[int] = []
            index = 0
            while index < size:
                c = string[index]
                if c == '\\':
                    index += 1
                elif c == '$' and string.startswith('{', index + 1):
                    stack.append(index)
                    index += 1
                elif c == '{':
                    stack.append(index)
                elif c == '}' and stack:
                    close[stack.pop()] = index
                index += 1

            # Walk backwards, so the answer for the index after a character, or after a group, is already known.
            sep = [-1] * (size + 1)
            comma = [-1] * (size + 1)
            end = [-1] * (size + 1)
            for index in range(size - 1, -1, -1):
                c = string[index]
                if c == '\\':
                    nxt = index + 2
                elif c == '{' or (c == '$' and string.startswith('{', index + 1)):
                    nxt = close[index] + 1 if close[index] != -1 else -1
                else:
                    nxt = index + 1
                if nxt == -1:
                    # The group is never closed, so nothing after it is at the top level.
                    continue
                nxt = min(nxt, size)
                if c == ',' or (c == '.' and string.startswith('..', index) and string[index + 2:index + 3] != '}'):
                    sep[index] = index
                else:
                    sep[index] = sep[nxt]
                comma[index] = index if c == ',' else comma[nxt]
                end[index] = index if c == '}' else end[nxt]
            self._scan_table = sep, comma, end

        return self._scan_table

    @property
    def seq_table(self) -> list[int]:
        """Get, for every index, the index of the first `..` from that index on (or -1 if there is none)."""

        if self._seq_table is None:
            string = self._string
            size = len(string)
            seq_table = [-1] * (size + 1)
            for index in range(size - 2, -1, -1):
                seq_table[index] = index if string.startswith('..', index) else seq_table[index + 1]
            self._seq_table = seq_table

        return self._seq_table

    @property
    def string(self) -> str:
        """Get the string being iterated."""

        return self._string

    def previous(self) -> str:  # pragma: no cover
        """Get previous char."""

        return self._string[self._index - 1]

    def advance(self, count: int) -> None:
        """Advanced the index."""

        self._index += count

    def rewind(self, count: int) -> None:
        """Rewind index."""

        if count > self._index:  # pragma: no cover
            raise ValueError("Can't rewind past beginning!")

        self._index -= count

    def iternext(self) -> str:
        """Iterate through characters of the string."""

        try:
            char = self._string[self._index]
            self._index += 1
        except IndexError as e:  # pragma: no cover
            raise StopIteration from e

        return char


class ExpandBrace:
    """Expand braces like in Bash."""

    def __init__(
        self,
        keep_escapes: bool = False,
        limit: int = DEFAULT_LIMIT,
        return_empty: bool = False
    ) -> None:
        """Initialize."""

        self.max_limit = limit
        self.expanding = False
        self.keep_escapes = keep_escapes
        self.return_empty = return_empty

    def account(self, count: int) -> int:
        """Ensure count is not exceeding the expectation."""

        if self.max_limit > 0 and count > self.max_limit:
            raise ExpansionLimitException(
                f'Brace expansion has exceeded the limit of {self.max_limit:d}'
            )
        return count

    def set_expanding(self) -> bool:
        """Set that we are expanding a sequence, and return whether a release is required by the caller."""

        status = not self.expanding
        if status:
            self.expanding = True
        return status

    def is_expanding(self) -> bool:
        """Get status of whether we are expanding."""

        return self.expanding

    def release_expanding(self, release: bool) -> None:
        """Release the expand status."""

        if release:
            self.expanding = False

    def scan_group(self, i: StringIter, index: int, bounded: bool) -> tuple[int, bool]:
        """
        Scan ahead, like Bash to find the `}` that ends the group starting at `index`.

        Returns the index of the closing `}` (or -1 if there is none) and whether Bash would treat the group
        as a sequence candidate: a top level `..` (not directly followed by `}`) and no top level comma.

        Bash only ever sees the slot a nested group is in, so when `bounded`, a top level `}` that doesn't end the
        group can only be the end of the slot, which means there is no closing `}`.

        Without `bounded`, a top level `}` that comes before any separator is skipped like Bash does at the top level.

        Nested groups are skipped as a whole using a table built once for the whole string, so the scan doesn't
        have to walk the rest of the pattern again for every `{`.
        """

        sep, comma, end = i.scan_table
        # The tables may be for a longer string that this one is a piece of, so ignore anything past the end.
        offset = i.offset
        limit = offset + len(i.string)
        index += offset
        first_sep = sep[index]
        if first_sep == -1 or first_sep >= limit or (bounded and end[index] != -1 and end[index] < first_sep):
            return -1, False
        # Once a separator is found, the next top level `}` ends the group.
        close = end[first_sep]
        if close == -1 or close >= limit:
            return -1, False
        # It is only a sequence candidate if no top level comma comes before the `}`.
        return close - offset, comma[first_sep] == -1 or comma[first_sep] > close

    def looks_like_sequence(self, i: StringIter, start: int, end: int) -> bool:
        """
        Check whether the group from `start` to its closing `}` at `end` starts like a sequence.

        This is Bash's loose `valid_seqterm` check: both sides of the first `..` must start like the same kind
        of term (integer or letter). Whether the sequence is really valid is not considered here.
        """

        string = i.string
        index = i.seq_table[start + i.offset] - i.offset
        if index < 0 or index >= end or index == start or string[start] == '.':
            return False
        # Match within the group without slicing it, so the check doesn't depend on the length of the group.
        left = RE_SEQ_TERM.match(string, start, end + 1)
        right = RE_SEQ_TERM_END.match(string, index + 2, end + 1)
        return bool(left and right and string[start].isalpha() == string[index + 2].isalpha())

    def literal_text(self, text: str) -> str:
        """Resolve escapes in text that is kept literally."""

        i = StringIter(text)
        return ''.join(self.get_escape(c, i) if c == '\\' else c for c in i)

    def get_escape(self, c: str, i: StringIter) -> str:
        """Get an escape."""

        try:
            escaped = next(i)
        except StopIteration:
            # Like Bash, a backslash with nothing after it to escape is kept as is.
            return c
        return c + escaped if self.keep_escapes else escaped

    def squash(self, *iterables: Iterable[str]) -> Iterator[str]:
        """
        Returns a generator that squashes iterables into one.

        ```
        ['this', 'that'], [[' and', ' or']] => ['this and', 'this or', 'that and', 'that or']
        ```
        """

        # `itertools.product` pools every input before it yields anything. Only inputs that follow one with
        # several values are replayed, so stream the first input that can have several values and pool only
        # the inputs after it. Leading single value lists become a fixed prefix.
        k = 0
        for it in iterables:
            if not (isinstance(it, list) and len(it) == 1):
                break
            k += 1

        head = [it[0] for it in iterables[:k]]  # type: ignore[index]
        if k == len(iterables):
            yield EMPTY if all(v is EMPTY for v in head) else ''.join(head)
            return

        prefix = ''.join(head)
        head_empty = all(v is EMPTY for v in head)
        rest = [list(it) for it in iterables[k + 1:]]

        if all(len(r) == 1 for r in rest):
            # Everything after the streamed input is a fixed suffix.
            tail = [r[0] for r in rest]
            suffix = ''.join(tail)
            empty = head_empty and all(v is EMPTY for v in tail)
            for v in iterables[k]:
                yield EMPTY if empty and v is EMPTY else prefix + v + suffix
            return

        for v in iterables[k]:
            empty = head_empty and v is EMPTY
            for x in itertools.product(*rest):
                if empty and all(i is EMPTY for i in x):
                    yield EMPTY
                else:
                    yield prefix + v + ''.join(x)

    def chain(self, *iterables: Any) -> Iterator[str]:
        """Chain iterables."""

        for iterable in iterables:
            yield from iterable

    def flatten(self, iterables: Any) -> Iterator[str]:
        """Flatten out results."""

        for item in iterables:
            if isinstance(item, list):
                yield from self.flatten(item)
                continue
            yield item

    def get_literals(
        self,
        c: str,
        i: StringIter,
        depth: int,
        ignore_end: bool = False
    ) -> tuple[list[str | Iterator[str]], int, bool]:
        """
        Get a string literal.

        Gather all the literal chars up to opening curly or closing brace.
        Also gather chars between braces and commas within a group (is_expanding).
        """

        result: list[str | Iterator[str]] = []
        word_start = 0
        is_dollar = False
        dollar_depth = 0
        count = 1
        literal = ''
        has_seq = False

        try:
            while c:
                ignore_brace = is_dollar
                is_dollar = False

                if c == '$':
                    is_dollar = True
                    literal += c

                elif c == '\\':
                    literal += self.get_escape(c, i)

                elif ((ignore_brace or dollar_depth) and c == '{') or (dollar_depth and c == '}'):
                    # Like Bash, `${` inhibits brace expansion until its closing `}`, so braces inside it are text.
                    literal += c
                    dollar_depth += 1 if c == '{' else -1

                elif c == '{':

                    if literal:
                        result.append(literal)
                        literal = ''

                    # Try and get the group
                    try:
                        seq, scount, expanded = self.get_sequence(next(i), i, depth + 1, word_start)
                        if expanded:
                            # Bash expands each postamble as a new word.
                            word_start = i.index
                        # The product never shrinks, so stop as soon as it passes the limit.
                        count = self.account(count * scount)
                        result.append(seq)
                    except StopIteration:
                        # There are no characters after `{`
                        # Save `{` and stop parsing.
                        literal += c
                        raise

                elif self.is_expanding() and not dollar_depth and (c == ',' or (c == '}' and not ignore_end)):
                    # We are Expanding within a group and found a group delimiter
                    # Return what we gathered before the group delimiters.

                    ignore_end = False

                    if literal:
                        result.append(literal)

                    i.rewind(1)
                    break

                elif not dollar_depth and c == '.' and i.match(RE_SEQ_SEP):
                    # Bash counts `..` like a comma when looking for the `}` that ends a top level group,
                    # unless `}` follows it, so the next `}` can end the group.
                    ignore_end = False
                    has_seq = True
                    literal += '..'

                else:
                    literal += c

                c = next(i)
        except StopIteration:
            # Ensure we store any remaining literals
            if literal:
                result.append(literal)

        return result, count, has_seq

    def get_sequence(self, c: str, i: StringIter, depth: int, word_start: int) -> tuple[str | Iterator[str], int, bool]:
        """
        Get the sequence.

        Get sequence between `{}`, such as: `{a,b}`, `{1..2[..inc]}`, etc.
        It will basically crawl to the end or find a valid series.
        """

        result: list[str | Iterator[str] | Iterable[str | Iterator[str]]] = []
        group_start = i.index - 1  # Index of the first character within the group.
        release = self.set_expanding()
        has_comma = False  # Used to indicate validity of group (`{1..2}` are an exception).
        has_seq = False  # Used to indicate a top level `..` that lets the next `}` end the group.
        is_empty = True  # Tracks whether the current slot is empty `{slot,slot,slot}`.
        counts = []

        # Detect numerical and alphabetic series: `{1..2}` etc.
        i.rewind(1)
        item, count = self.get_range(i)
        i.advance(1)
        if item is not None:
            self.release_expanding(release)
            return item, self.account(count), True

        # Bash decides up front whether a group is a sequence candidate and, if so, whether it looks like a sequence.
        # A group that looks like one but isn't valid is kept as text, nested groups and all. A group that doesn't
        # even look like one is abandoned: Bash skips just the `{` and tries again with what follows.
        # Without a `..` ahead, the group can't be a sequence candidate, so skip the scan.
        end, is_seq = self.scan_group(i, group_start, depth > 1) if i.last_seq >= group_start else (-1, False)
        if is_seq and end != -1:
            self.release_expanding(release)
            if self.looks_like_sequence(i, group_start, end):
                i.advance(end + 1 - i.index)
                return '{' + self.literal_text(i.string[group_start:end]) + '}', 1, False
            if depth == 1:
                # Continue the current word from just after the `{`.
                i.rewind(i.index - group_start)
                return '{', 1, False
            # Nested groups are confined to their slot, so expand what follows the `{` on its own.
            sub, scount = self.expand_isolated(i, group_start, end + 1)
            i.advance(end + 1 - i.index)
            if isinstance(sub, str):
                return '{' + sub, 1, False
            return self.squash(['{'], sub), scount, False

        try:
            while True:
                # Bash has some special top level logic. if `}` follows `{` but hasn't matched
                # a group yet, keep going except when the first 2 bytes of the current
                # postamble are `{}` which gets completely ignored.
                keep_looking = depth == 1 and not has_comma and not has_seq
                if (c == '}' and (not keep_looking or i.index == word_start + 2)):
                    self.release_expanding(release)

                    # Handle empty slot
                    if is_empty:
                        result.append(EMPTY)
                        if has_comma:
                            counts.append(1)

                    # Sequence is not valid
                    if not has_comma:
                        flat = list(self.flatten(result))
                        if all(isinstance(r, str) for r in flat):
                            return '{' + ''.join(flat) + '}', 1, False
                        temp = self.squash(
                            ['{'],
                            *([r] if isinstance(r, str) else r for r in flat),
                            ['}']
                        )
                        return temp, self.account(math.prod(counts, start=1)), False

                    # Format return for a sequence
                    fin: list[Any] = []
                    start = 0
                    l = len(result)
                    for e, x in enumerate(result):
                        if not isinstance(x, str):
                            if e != start:
                                fin.append(result[start:e])
                            if isinstance(x, list):
                                fin.append(self.squash(*([y] if isinstance(y, str) else y for y in x)))
                            else:
                                fin.append(x)
                            start = e + 1
                    if start < l:
                        fin.append(result[start:])
                    # Chain once: chaining piece by piece would nest a generator for every alternative.
                    return self.chain(*fin), self.account(sum(counts)), True

                elif c == ',':
                    # Must be the first element in the list.
                    has_comma = True
                    if is_empty:
                        result.append(EMPTY)
                        counts.append(1)
                    else:
                        is_empty = True

                else:
                    # Lower level: Try to find group, but give up if cannot acquire.
                    value, lcount, has_seq = self.get_literals(c, i, depth, keep_looking)
                    counts.append(lcount)
                    if value is not None:
                        if len(value) > 1:
                            result.append(value)
                        else:
                            result.extend(value)
                        is_empty = False

                c = next(i)

        except StopIteration:
            self.release_expanding(release)

        # Handle empty slot
        if has_comma and is_empty:
            result.append(EMPTY)

        # Sequence is not valid
        parts: list[str] = []
        for e, slot in enumerate(result):
            if e:
                parts.append(',')
            parts.extend(self.flatten([slot]))
        if all(isinstance(r, str) for r in parts):
            return '{' + ''.join(parts), 1, False
        temp = self.squash(['{'], *([r] if isinstance(r, str) else r for r in parts))
        return temp, self.account(math.prod(counts, start=1)), False

    def get_range(self, i: StringIter) -> tuple[Iterator[str] | None, int]:
        """
        Check and retrieve range if value is a valid range.

        Here we are looking to see if the value is series or range.
        We look for `{1..2[..inc]}` or `{a..z[..inc]}` (negative numbers are fine).
        """

        index = i.index
        try:
            m = i.match(RE_INT_ITER)
            if m:
                return self.get_int_range(m)

            m = i.match(RE_CHR_ITER)
            if m:
                return self.get_char_range(m)
        except Exception:
            i.rewind(i.index - index)
            pass

        return None, 0

    def format_values(self, values: Iterable[int], padding: int) -> Iterator[str]:
        """Get padding adjusting for negative values."""

        for value in values:
            yield str(value).zfill(padding) if padding else str(value)

    def get_int_range(self, m: re.Match[str]) -> tuple[Iterator[str], int]:
        """Get an integer range between start and end and increments of increment."""

        # Capture zero padding and at most 20 significant digits. The extra digit ensures
        # values longer than a 64-bit integer are rejected instead of silently truncated.
        spad = m.start(2), m.end(2)
        off = m.start(1)
        start = m.group(1)[:spad[0] - off] + m.group(1)[spad[1] - off:spad[1] - off + 20]

        epad = m.start(4), m.end(4)
        off = m.start(3)
        end = m.group(3)[:epad[0] - off] + m.group(3)[epad[1] - off :epad[1] - off  + 20]

        ipad = m.start(6), m.end(6)
        off = m.start(5)
        increment = m.group(5)[0:ipad[0] - off] + m.group(5)[ipad[1] - off:ipad[1] - off + 20] if m.group(5) else '1'

        # Ensure values are within 64 bit range.
        first = int64(start)
        last = int64(end)
        if abs(last - first) > MAX_INT_64:
            raise ValueError('Range is larger than the signed 64-bit storage type')
        inc = max(1, int64(increment))

        # Bash's zero-padding rule: padding is only enabled when an operand, as written,
        # starts with `0` (or `-0`). A unary `+` sign never enables padding, but once
        # padding is enabled by either operand, the full written width of both operands
        # (signs included) is honored.
        arm = bool((spad[1] - spad[0]) and not start.startswith('+'))
        arm = arm or bool((epad[1] - epad[0]) and not end.startswith('+'))
        spad_len = spad[1] - spad[0]
        epad_len = epad[1] - epad[0]
        padding = max(spad_len + len(start), epad_len + len(end)) if arm else 0

        if first < last:
            span = abs(last - first + 1)
            ainc = abs(inc)
            count = (span + ainc - 1) // ainc if ainc <= span else 1
            r = range(first, last + 1, inc)
        else:
            span = abs(first - last + 1)
            ainc = abs(inc)
            count = (span + ainc - 1) // ainc if ainc <= span else 1
            r = range(first, last - 1, -inc)

        return self.format_values(r, padding), count

    def get_char_range(self, m: re.Match[str]) -> tuple[Iterator[str], int]:
        """Get a range of alphabetic characters."""

        start = m.group(1)
        end = m.group(2)

        # Capture zero padding extent and capture numerical values without padding and limited to 19 digits.
        # 64-bit integers are no longer than 19 digits.
        ipad = m.start(4), m.end(4)
        off = m.start(3)
        increment = m.group(3)[0:ipad[0] - off] + m.group(3)[ipad[1] - off:ipad[1] - off + 20] if m.group(3) else '1'

        # Ensure values are within 64 bit range.
        inc = max(1, int64(increment))

        inverse = start > end
        alpha = _nalpha if inverse else _alpha

        first = alpha.index(start)
        last = alpha.index(end)

        if first < last:
            span = last - first + 1
            count = math.ceil(span / inc) if inc <= abs(span) else 1
            r = range(first, last + 1, inc)
        else:
            span = first - last + 1
            count = math.ceil(span / inc) if inc <= abs(span) else 1
            r = range(first, last - 1, -inc)
        return (alpha[i] for i in r), count

    def expand_isolated(self, parent: StringIter, start: int, end: int) -> tuple[str | Iterator[str], int]:
        """Expand a piece of the parent's text on its own, as though it were not inside a group."""

        expanding = self.expanding
        self.expanding = False
        try:
            i = StringIter(parent.string[start:end], parent, start)
            values, count, _ = self.get_literals(next(i), i, 0)
        finally:
            self.expanding = expanding

        # Keep a single literal value as a string so that `squash` can treat it as a fixed prefix.
        literals = [v for v in values if isinstance(v, str)]
        if len(literals) == len(values):
            return ''.join(literals), 1

        results = self.squash(*([v] if isinstance(v, str) else v for v in values))
        return results, count

    def expand_str(self, string: str) -> Iterator[str]:
        """Expand the string."""

        i = StringIter(string)
        values, _, _ = self.get_literals(next(i), i, 0)

        # Squash the nested list by calculating the combinations
        results = self.squash(*([v] if isinstance(v, str) else v for v in values))
        return results

    def expand(self, string: str) -> Iterator[str]:
        """Expand."""

        self.expanding = False
        found_literal = False
        if string:
            for x in self.expand_str(string):
                if x is EMPTY:
                    continue
                found_literal = True
                yield x

        if not found_literal and self.return_empty:
            yield ""
