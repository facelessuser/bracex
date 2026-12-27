"""
Test braces.

Looking for brace test cases, I stumbled on https://github.com/juliangruber/brace-expansion.
The project contained great tests that mirror Bash 4.3's behavior.  And while this library
was written independently, we used their test sweet to bring this up to Bash 4.3 standard.
"""
import sys
import unittest
import pytest
import bracex
import ast
import re
import subprocess
import textwrap
import time
from unittest import mock

RE_REMOVE = re.compile(r'^\[|\]$')
BRE_REMOVE = re.compile(br'^\[|\]$')


def get_bash_cases():
    """Setup module."""

    re_split = re.compile(r'><><><><')

    with open('tests/brace-results.txt', 'r') as r:
        # Split by test cases
        results = re_split.split(r.read())
        results.pop()
        # Split by line within test case
        wanted = [x.split('\n') for x in results]

    with open('tests/brace-cases.txt', 'r') as r:
        # Split by line ignoring commented lines.
        # We may have blank lines that get included,
        # But the test will compare those too, so it
        # isn't a problem.
        cases = [x.strip() for x in r.read().split('\n') if not x.startswith('#')]
        cases.pop()

    bash_cases = []
    while cases:
        bash_cases.append((cases.pop(0), wanted.pop(0)))
    return bash_cases


class TestBraces:
    """Test globbing."""

    dollar_cases = [
        ['${1..3}', ['${1..3}']],
        ['${a,b}${c,d}', ['${a,b}${c,d}']],
        ['x${a,b}x${c,d}x', ['x${a,b}x${c,d}x']],
        ['{a,${b}}', ['a', '${b}']],
        ['{${a,b},c}', ['${a,b}', 'c']],
        ['{a,${b{c}d}e}', ['a', '${b{c}d}e']],
        [r'{a,${b\}c}}', ['a', '${b}c}']],
        # Like Bash, `${` inhibits brace expansion until its closing `}`
        ['${x{1..2}}', ['${x{1..2}}']],
        ['${x{a,b}}', ['${x{a,b}}']],
        ['{a,${x{1..2}}}', ['a', '${x{1..2}}']],
        ['{a,${x{c,d}}}', ['a', '${x{c,d}}']],
        ['x${y{a,b}}z', ['x${y{a,b}}z']],
        ['${u:-{1..2}}', ['${u:-{1..2}}']],
        ['a${u-{b,c}}d', ['a${u-{b,c}}d']],
        ['${u:-${v:+{a,b}}}', ['${u:-${v:+{a,b}}}']],
        ['${u:-{1..2}}{a,b}', ['${u:-{1..2}}a', '${u:-{1..2}}b']],
        ['${u:-{a,b}', ['${u:-{a,b}']],
        [r'${u:-{a,b\}}', ['${u:-{a,b}}']],
        ['q{b}${b,c}z', ['q{b}${b,c}z']],
        ['{a${x:-..b}},c}', ['a${x:-..b}}', 'c']]
    ]

    empty_cases = [
        ['-v{,,,,}', ['-v', '-v', '-v', '-v', '-v']],
        ['{,,}', []],
        ['', []]
    ]

    negative_incr_cases = [
        ['{3..1}', ['3', '2', '1']],
        ['{10..8}', ['10', '9', '8']],
        ['{10..08}', ['10', '09', '08']],
        ['{c..a}', ['c', 'b', 'a']],
        ['{4..0..2}', ['4', '2', '0']],
        ['{4..0..-2}', ['4', '2', '0']],
        ['{e..a..2}', ['e', 'c', 'a']]
    ]

    nested_cases = [
        ['{a,b{1..3},c}', ['a', 'b1', 'b2', 'b3', 'c']],
        ['{{A..Z},{a..z}}', list('ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz')],
        ['ppp{,config,oe{,conf}}', ['ppp', 'pppconfig', 'pppoe', 'pppoeconf']],
        # Bash keeps a group that starts like a sequence as text, nested groups included
        ['{1..3{a,b}}', ['{1..3{a,b}}']],
        ['x{1..3{a,b}}y{c,d}', ['x{1..3{a,b}}yc', 'x{1..3{a,b}}yd']],
        ['{1..3{a,b\\}}}', ['{1..3{a,b}}}']],
        # But if it doesn't even start like a sequence, nested groups still expand
        ['{1..{a,b}}', ['{1..a}', '{1..b}']]
    ]

    order_cases = [
        ['a{d,c,b}e', ['ade', 'ace', 'abe']]
    ]

    pad_cases = [
        ['{09..11}', ['09', '10', '11']],
        ['{-03..2}', ['-03', '-02', '-01', '000', '001', '002']],
        ['{004..-4..2}', ['004', '002', '000', '-02', '-04']],
        ['{9..11}', ['9', '10', '11']]
    ]

    sequence_cases = [
        ['a{1..2}b{2..3}c', ['a1b2c', 'a1b3c', 'a2b2c', 'a2b3c']],
        ['{1..2}{2..3}', ['12', '13', '22', '23']],
        ['{0..8..2}', ['0', '2', '4', '6', '8']],
        ['{1..8..2}', ['1', '3', '5', '7']],
        ['{3..-2}', ['3', '2', '1', '0', '-1', '-2']],
        ['1{a..b}2{b..c}3', ['1a2b3', '1a2c3', '1b2b3', '1b2c3']],
        ['{a..b}{b..c}', ['ab', 'ac', 'bb', 'bc']],
        ['{a..k..2}', ['a', 'c', 'e', 'g', 'i', 'k']],
        ['{b..k..2}', ['b', 'd', 'f', 'h', 'j']]
    ]

    trailing_backslash_cases = [
        # Bash keeps a backslash that has nothing after it to escape: [pattern, result, result keeping escapes]
        ['{a,b,c}\\', ['a\\', 'b\\', 'c\\'], ['a\\', 'b\\', 'c\\']],
        ['a\\', ['a\\'], ['a\\']],
        ['\\', ['\\'], ['\\']],
        ['a{b,c\\', ['a{b,c\\'], ['a{b,c\\']],
        ['_\\{_\\,}_\\', ['_{_,}_\\'], ['_\\{_\\,}_\\']]
    ]

    @pytest.mark.parametrize('group, expected', [
        ('{1..1}', '1'),
        ('{a}', '{a}'),
        ('{}', '{}'),
    ])
    @pytest.mark.parametrize('binary', [False, True])
    def test_many_adjacent_groups(self, group, expected, binary):
        """Adjacent groups need no Python frame for every parsed part."""

        pattern = group * 1200
        result = expected * 1200
        if binary:
            pattern = pattern.encode('ascii')
            result = result.encode('ascii')
        self.assert_equal(bracex.expand(pattern), [result])

    def test_many_adjacent_groups_with_alternatives(self):
        """Keep Cartesian product order and empty alternatives in a flat word."""

        prefix = '{1..1}' * 1200
        self.assert_equal(
            list(bracex.iexpand(prefix + '{a,b}{,c}')),
            ['1' * 1200 + suffix for suffix in ('a', 'ac', 'b', 'bc')]
        )
        with pytest.raises(bracex.ExpansionLimitException):
            bracex.expand(prefix + '{a,b}{,c}', limit=3)

    def test_many_adjacent_groups_in_slot(self):
        """Adjacent groups inside a group's slot need no Python frame for every parsed part either."""

        prefix = '{1..1}' * 1200
        pattern = '{' + prefix + '{a,b}{,c},d}'
        self.assert_equal(
            bracex.expand(pattern),
            ['1' * 1200 + suffix for suffix in ('a', 'ac', 'b', 'bc')] + ['d']
        )
        with pytest.raises(bracex.ExpansionLimitException):
            bracex.expand(pattern, limit=4)

    def test_many_alternatives_in_list(self):
        """Joining the alternatives of a long comma list needs no Python frame for every alternative."""

        pattern = '{' + ','.join(['a', '{1..1}', 'b{c,d}'] * 1200) + '}'
        self.assert_equal(bracex.expand(pattern, limit=0), ['a', '1', 'bc', 'bd'] * 1200)
        with pytest.raises(bracex.ExpansionLimitException):
            bracex.expand(pattern, limit=4799)

    def test_range_is_lazy(self):
        """Requesting one expansion should only format one range value, even with surrounding text."""

        format_values = bracex.ExpandBrace.format_values

        for pattern, expected in (
            ('{01..03}', ['01', '02', '03']),
            ('a{01..03}b', ['a01b', 'a02b', 'a03b']),
            ('{x,a{01..03}b}', ['x', 'a01b', 'a02b', 'a03b']),
            ('{01..03}{a,b}', ['01a', '01b', '02a', '02b', '03a', '03b']),
            ('{a}{01..03}', ['{a}01', '{a}02', '{a}03']),
            ('{}{01..03}', ['{}01', '{}02', '{}03']),
            ('{1..2a}{01..03}', ['{1..2a}01', '{1..2a}02', '{1..2a}03']),
            ('{x..{01..03}}', ['{x..01}', '{x..02}', '{x..03}']),
            ('{x,{y..{01..03}}}', ['x', '{y..01}', '{y..02}', '{y..03}']),
            ('{x,{yy..b}{01..03}}', ['x', '{yy..b}01', '{yy..b}02', '{yy..b}03']),
            ('{x,{yy..{b}}{01..03}}', ['x', '{yy..{b}}01', '{yy..{b}}02', '{yy..{b}}03']),
        ):
            formatted = []

            def track_values(self, values, padding, formatted=formatted):
                for value in format_values(self, values, padding):
                    formatted.append(value)
                    yield value

            with mock.patch.object(bracex.ExpandBrace, 'format_values', track_values):
                results = bracex.iexpand(pattern)
                first = next(results)
                if expected[0] == 'x':
                    assert formatted == []
                    second = next(results)
                    assert formatted == ['01']
                    self.assert_equal([first, second, *results], expected)
                else:
                    assert formatted == ['01']
                    self.assert_equal([first, *results], expected)

    def test_limit_stops_parsing_adjacent_groups(self):
        """The limit is raised by the group that exceeds it, without parsing the groups that follow."""

        get_sequence = bracex.ExpandBrace.get_sequence
        with mock.patch.object(bracex.ExpandBrace, 'get_sequence', autospec=True, side_effect=get_sequence) as spy:
            with pytest.raises(bracex.ExpansionLimitException):
                bracex.expand('{a,b}' * 100, limit=100)

        # `2 ** 7` is the first product over the limit.
        assert spy.call_count == 7

    @staticmethod
    def eval_str_esc(string):
        r"""Evaluate buffer as a string buffer counting things like \\ as \."""

        return ast.literal_eval('"%s"' % string.strip().replace('"', '\\"'))

    @staticmethod
    def assert_equal(a, b):
        """Assert equal."""

        assert a == b, "Comparison between objects yielded False."

    @classmethod
    def eval_brace_cases(cls, case):
        """Evaluate the brace cases."""

        print("PATTERN: ", case[0])
        expanded_pattern = []
        try:
            expanded_pattern.extend(
                list(bracex.iexpand(case[0]))
            )
        except Exception:
            expanded_pattern.append(case[0])
        result = expanded_pattern
        goal = case[1]
        print('TEST: ', result, '<=^=>', goal, '\n')
        cls.assert_equal(result, goal)

    @pytest.mark.parametrize("case", trailing_backslash_cases)
    def test_trailing_backslash(self, case):
        """Test that a trailing backslash is kept, with or without keeping escapes."""

        self.assert_equal(bracex.expand(case[0]), case[1])
        self.assert_equal(bracex.expand(case[0], keep_escapes=True), case[2])

    @pytest.mark.parametrize("case", dollar_cases)
    def test_dollar_expand(self, case):
        """Test that dollar expansions don't expand."""

        self.eval_brace_cases(case)

    @pytest.mark.parametrize("case", empty_cases)
    def test_empty_expand(self, case):
        """Test empty expansion."""

        self.eval_brace_cases(case)

    @pytest.mark.parametrize("case", negative_incr_cases)
    def test_negative_incr_expand(self, case):
        """Test negative increment expansion."""

        self.eval_brace_cases(case)

    @pytest.mark.parametrize("case", nested_cases)
    def test_nested_expand(self, case):
        """Test nested expansion."""

        self.eval_brace_cases(case)

    @pytest.mark.parametrize("case", order_cases)
    def test_order_expand(self, case):
        """Test ordered expansion."""

        self.eval_brace_cases(case)

    @pytest.mark.parametrize("case", pad_cases)
    def test_pad_expand(self, case):
        """Test padded expansion."""

        self.eval_brace_cases(case)

    @pytest.mark.parametrize("case", sequence_cases)
    def test_sequence_expand(self, case):
        """Test sequence expansion."""

        self.eval_brace_cases(case)

    @pytest.mark.parametrize("case", get_bash_cases())
    def test_bash_cases(self, case):
        """Test bash cases."""

        test_case = self.eval_str_esc(case[0])
        entry = case[1]

        print('TEST: ', test_case)
        self.assert_equal(test_case, entry[0])
        expansions = bracex.expand(test_case)
        if not (len(expansions) == 1 and not expansions[0]):
            index = 1
            for a in expansions:
                b = RE_REMOVE.sub('', entry[index])
                print('    ', a, '<==>', b)
                self.assert_equal(a, b)
                index += 1

        # Bytes
        test_case = test_case.encode('utf-8')
        self.assert_equal(test_case, entry[0].encode('utf-8'))
        expansions = bracex.expand(test_case)
        if not (len(expansions) == 1 and not expansions[0]):
            index = 1
            for a in expansions:
                b = BRE_REMOVE.sub(b'', entry[index].encode('utf-8'))
                print('    ', a, '<==>', b)
                self.assert_equal(a, b)
                index += 1


class TestMisc(unittest.TestCase):
    """Test miscellaneous cases."""

    def test_brace_free_string_returns_itself(self):
        """A string with no brace meta-characters must expand to [itself] regardless of length (no recursion error)."""

        old = sys.getrecursionlimit()
        sys.setrecursionlimit(1000)
        try:
            s = "a" * 4000
            assert bracex.expand(s) == [s]
        finally:
            sys.setrecursionlimit(old)

    def test_unbalanced_braces_parse_is_not_exponential(self):
        """
        Parsing N unmatched '{' must not invoke the parser 2**(N-1) times.

        A bounded parser is roughly linear in input length.
        """

        EB = bracex.ExpandBrace
        original = EB.get_sequence
        calls = [0]

        def counting(self, *args, **kwargs):
            calls[0] += 1
            return original(self, *args, **kwargs)

        EB.get_sequence = counting
        try:
            n = 16
            bracex.expand("{" * n)
            assert calls[0] < 100 * n, calls[0]  # 2**15 == 32768 on a vulnerable build
        finally:
            EB.get_sequence = original

    def test_sequence_like_groups_scan_is_not_quadratic(self):
        """
        Looking ahead from each `{` for the end of its group must not walk the rest of the pattern every time.

        Each `{x..` here is a sequence-like group that Bash abandons, so parsing resumes right after its `{`.
        """

        class CountingStr(str):
            """String that counts how often it is indexed (the scan walks the pattern by index)."""

            count = 0

            def __getitem__(self, key):
                CountingStr.count += 1
                return super().__getitem__(key)

        pattern = CountingStr('{x..' * 1000 + '}' * 1000)
        self.assertEqual(bracex.expand(pattern), [pattern])
        # About `len(pattern) ** 2 / 8` (3,000,000) on a quadratic build.
        self.assertLess(CountingStr.count, 10 * len(pattern))

    def test_isolated_groups_share_scan_tables(self):
        """Nested groups that are expanded on their own must not build the lookup tables again."""

        class RecordingIter(bracex.StringIter):
            """String iterator that records every instance."""

            created = []

            def __init__(self, *args, **kwargs):
                super().__init__(*args, **kwargs)
                self.created.append(self)

        for depth in (1, 30):
            with self.subTest(depth=depth):
                RecordingIter.created.clear()
                pattern = '{q,{x..' * depth + '-' + '}}' * depth
                with mock.patch.object(bracex, 'StringIter', RecordingIter):
                    self.assertEqual(len(bracex.expand(pattern)), depth + 1)
                root, *nested = RecordingIter.created
                self.assertTrue(nested)
                for i in nested:
                    self.assertIs(i.scan_table, root.scan_table)
                    self.assertIs(i.seq_table, root.seq_table)

    def test_empty_return(self):
        """Return at least `[""]` if there are no expansions."""

        self.assertEqual(bracex.expand('{,,,}', return_empty=True), [''])

    def test_adjacent_empty_groups(self):
        """Adjacent groups of only empty alternatives produce nothing, but keep text around them."""

        self.assertEqual(bracex.expand('{,}{,}'), [])
        self.assertEqual(bracex.expand('{,}{,}', return_empty=True), [''])
        self.assertEqual(bracex.expand('a{,}{,}'), ['a'] * 4)
        self.assertEqual(bracex.expand('{,}{,}b'), ['b'] * 4)


class TestExpansionLimit(unittest.TestCase):
    """Test brace expansion limit."""

    def test_expansion_limit_expand(self):
        """Test expansion limit."""

        self.assertEqual(len(bracex.expand('text{1,2}text{{3,4,{5,6}text{7,8}},{9}}', limit=14)), 14)
        with self.assertRaises(bracex.ExpansionLimitException):
            bracex.expand('text{1,2}text{{3,4,{5,6}text{7,8}},{9}}', limit=13)

    def test_expansion_no_limit_expand(self):
        """Test expansion no limit."""

        self.assertEqual(len(bracex.expand('text{1,2}text{{3,4,{5,6}text{7,8}},{9}}', limit=0)), 14)

    def test_expansion_char_limt_expand(self):
        """Test expansion character limit with `expand`."""

        self.assertEqual(len(bracex.expand('{a..k}', limit=11)), 11)
        with self.assertRaises(bracex.ExpansionLimitException):
            bracex.expand('{a..k}', limit=10)

    def test_expansion_char_reverse_limt_expand(self):
        """Test expansion character reversed limit with `expand`."""

        self.assertEqual(len(bracex.expand('{k..a}', limit=11)), 11)
        with self.assertRaises(bracex.ExpansionLimitException):
            bracex.expand('{k..a}', limit=10)

    def test_expansion_char_limt_expand_step2(self):
        """Test expansion character limit with `expand` step 2."""

        self.assertEqual(len(bracex.expand('{a..k..2}', limit=6)), 6)
        with self.assertRaises(bracex.ExpansionLimitException):
            bracex.expand('{a..k..2}', limit=5)

    def test_expansion_char_limt_expand_step3(self):
        """Test expansion character limit with `expand` step 3."""

        self.assertEqual(len(bracex.expand('{a..k..3}', limit=4)), 4)
        with self.assertRaises(bracex.ExpansionLimitException):
            bracex.expand('{a..k..3}', limit=3)

    def test_expansion_char_limt_expand_step5(self):
        """Test expansion character limit with `expand` step 5."""

        self.assertEqual(len(bracex.expand('{a..k..5}', limit=3)), 3)
        with self.assertRaises(bracex.ExpansionLimitException):
            bracex.expand('{a..k..5}', limit=2)

    def test_expansion_char_reverse_limt_expand_step2(self):
        """Test expansion character reversed limit with `expand` step 2."""

        self.assertEqual(len(bracex.expand('{k..a..2}', limit=6)), 6)
        with self.assertRaises(bracex.ExpansionLimitException):
            bracex.expand('{k..a..2}', limit=5)

    def test_expansion_char_reverse_limt_expand_step3(self):
        """Test expansion character reversed limit with `expand` step 3."""

        self.assertEqual(len(bracex.expand('{k..a..3}', limit=4)), 4)
        with self.assertRaises(bracex.ExpansionLimitException):
            bracex.expand('{k..a..3}', limit=3)

    def test_expansion_char_reverse_limt_expand_step5(self):
        """Test expansion character reversed limit with `expand` step 5."""

        self.assertEqual(len(bracex.expand('{k..a..5}', limit=3)), 3)
        with self.assertRaises(bracex.ExpansionLimitException):
            bracex.expand('{k..a..5}', limit=2)

    def test_expansion_char_limt_expand_step2_neg(self):
        """Test expansion character limit with `expand` step -2."""

        self.assertEqual(len(bracex.expand('{a..k..-2}', limit=6)), 6)
        with self.assertRaises(bracex.ExpansionLimitException):
            bracex.expand('{a..k..-2}', limit=5)

    def test_expansion_char_limt_expand_step3_neg(self):
        """Test expansion character limit with `expand` step -3."""

        self.assertEqual(len(bracex.expand('{a..k..-3}', limit=4)), 4)
        with self.assertRaises(bracex.ExpansionLimitException):
            bracex.expand('{a..k..-3}', limit=3)

    def test_expansion_char_limt_expand_step5_neg(self):
        """Test expansion character limit with `expand` step -5."""

        self.assertEqual(len(bracex.expand('{a..k..-5}', limit=3)), 3)
        with self.assertRaises(bracex.ExpansionLimitException):
            bracex.expand('{a..k..-5}', limit=2)

    def test_expansion_char_reverse_limt_expand_step2_neg(self):
        """Test expansion character reversed limit with `expand` step -2."""

        self.assertEqual(len(bracex.expand('{k..a..-2}', limit=6)), 6)
        with self.assertRaises(bracex.ExpansionLimitException):
            bracex.expand('{k..a..-2}', limit=5)

    def test_expansion_char_reverse_limt_expand_step3_neg(self):
        """Test expansion character reversed limit with `expand` step -3."""

        self.assertEqual(len(bracex.expand('{k..a..-3}', limit=4)), 4)
        with self.assertRaises(bracex.ExpansionLimitException):
            bracex.expand('{k..a..-3}', limit=3)

    def test_expansion_char_reverse_limt_expand_step5_neg(self):
        """Test expansion character reversed limit with `expand` step -5."""

        self.assertEqual(len(bracex.expand('{k..a..-5}', limit=3)), 3)
        with self.assertRaises(bracex.ExpansionLimitException):
            bracex.expand('{k..a..-5}', limit=2)

    def test_expansion_num_limt_expand(self):
        """Test expansion numeric limit with `expand`."""

        self.assertEqual(len(bracex.expand('{1..11}', limit=11)), 11)
        with self.assertRaises(bracex.ExpansionLimitException):
            bracex.expand('{1..11}', limit=10)

    def test_expansion_num_reverse_limt_expand(self):
        """Test expansion numeric reversed limit with `expand`."""

        self.assertEqual(len(bracex.expand('{11..1}', limit=11)), 11)
        with self.assertRaises(bracex.ExpansionLimitException):
            bracex.expand('{11..1}', limit=10)

    def test_large_integer_range_limit_boundaries(self):
        """Count large integer ranges exactly at the expansion limit."""

        limit = 1000
        step = 2**53
        ranges = (
            (-(2**63), 1),
            (2**63 - 1, -1),
        )

        for start, direction in ranges:
            with self.subTest(start=start):
                at_limit_end = start + direction * (limit - 1) * step
                over_limit_end = start + direction * limit * step
                at_limit = f'{{{start}..{at_limit_end}..{step}}}'
                over_limit = f'{{{start}..{over_limit_end}..{step}}}'

                results = bracex.expand(at_limit, limit=limit)
                self.assertEqual(len(results), limit)
                self.assertEqual(results[0], str(start))
                self.assertEqual(results[-1], str(at_limit_end))

                with self.assertRaises(bracex.ExpansionLimitException):
                    bracex.expand(over_limit, limit=limit)

                self.assertEqual(len(bracex.expand(over_limit, limit=limit + 1)), limit + 1)
                self.assertEqual(len(bracex.expand(over_limit, limit=0)), limit + 1)

    def test_expansion_num_negative_limt_expand(self):
        """Test expansion numeric negative limit with `expand`."""

        self.assertEqual(len(bracex.expand('{-1..-11}', limit=11)), 11)
        with self.assertRaises(bracex.ExpansionLimitException):
            bracex.expand('{-1..-11}', limit=10)

    def test_expansion_num_negative_reversed_limt_expand(self):
        """Test expansion numeric negative reversed limit with `expand`."""

        self.assertEqual(len(bracex.expand('{-11..-1}', limit=11)), 11)
        with self.assertRaises(bracex.ExpansionLimitException):
            bracex.expand('{-11..-1}', limit=10)

    def test_expansion_num_limt_expand_step(self):
        """Test expansion numeric limit with `expand` step."""

        self.assertEqual(len(bracex.expand('{1..11..5}', limit=3)), 3)
        with self.assertRaises(bracex.ExpansionLimitException):
            bracex.expand('{1..11..5}', limit=2)

    def test_expansion_num_reverse_limt_expand_step(self):
        """Test expansion numeric reversed limit with `expand` step."""

        self.assertEqual(len(bracex.expand('{11..1..3}', limit=4)), 4)
        with self.assertRaises(bracex.ExpansionLimitException):
            bracex.expand('{11..1..3}', limit=3)

    def test_expansion_num_negative_limt_expand_step(self):
        """Test expansion numeric negative limit with `expand`."""

        self.assertEqual(len(bracex.expand('{-1..-11..2}', limit=6)), 6)
        with self.assertRaises(bracex.ExpansionLimitException):
            bracex.expand('{-1..-11..2}', limit=5)

    def test_expansion_num_negative_reversed_limt_expand_step(self):
        """Test expansion numeric negative reversed limit with `expand`."""

        self.assertEqual(len(bracex.expand('{-11..-1..7}', limit=2)), 2)
        with self.assertRaises(bracex.ExpansionLimitException):
            bracex.expand('{-11..-1..7}', limit=1)

    def test_expansion_num_limt_expand_neg_step(self):
        """Test expansion numeric limit with `expand` negative step."""

        self.assertEqual(len(bracex.expand('{1..11..-5}', limit=3)), 3)
        with self.assertRaises(bracex.ExpansionLimitException):
            bracex.expand('{1..11..-5}', limit=2)

    def test_expansion_num_reverse_limt_expand_neg_step(self):
        """Test expansion numeric reversed limit with `expand` negative step."""

        self.assertEqual(len(bracex.expand('{11..1..-3}', limit=4)), 4)
        with self.assertRaises(bracex.ExpansionLimitException):
            bracex.expand('{11..1..-3}', limit=3)

    def test_expansion_num_negative_limt_expand_neg_step(self):
        """Test expansion numeric negative limit with `expand` negative step."""

        self.assertEqual(len(bracex.expand('{-1..-11..-2}', limit=6)), 6)
        with self.assertRaises(bracex.ExpansionLimitException):
            bracex.expand('{-1..-11..-2}', limit=5)

    def test_expansion_num_negative_reversed_limt_expand_neg_step(self):
        """Test expansion numeric negative reversed limit with `expand` negative step."""

        self.assertEqual(len(bracex.expand('{-11..-11..-7}', limit=1)), 1)
        with self.assertRaises(bracex.ExpansionLimitException):
            bracex.expand('{-11..-1..-7}', limit=1)

    def test_empty_start_slot(self):
        """Test when starting slot is empty."""

        self.assertEqual(len(bracex.expand('a{1,2,}', limit=3)), 3)
        with self.assertRaises(bracex.ExpansionLimitException):
            bracex.expand('a{,1,2}', limit=2)

    def test_empty_end_slot(self):
        """Test when ending slot is empty."""

        self.assertEqual(len(bracex.expand('a{1,2,}', limit=3)), 3)
        with self.assertRaises(bracex.ExpansionLimitException):
            bracex.expand('a{1,2,}', limit=2)

    def test_empty_middle_slot(self):
        """Test when middle slot is empty."""

        self.assertEqual(len(bracex.expand('a{1,,2}', limit=3)), 3)
        with self.assertRaises(bracex.ExpansionLimitException):
            bracex.expand('a{1,,2}', limit=2)

    def test_empty_braces(self):
        """Test empty braces."""

        self.assertEqual(len(bracex.expand('{}{}{}', limit=1)), 1)

    def test_limit_is_enforced_for_empty_slots(self):
        """
        Empty comma slots must be counted.

        An input that yields 5001 results under limit=1000 must raise, not return silently.
        """

        with self.assertRaises(bracex.ExpansionLimitException):
            bracex.expand("-v{" + "," * 5000 + "}", limit=1000)

    def test_empty_group_does_not_zero_a_counted_sibling(self):
        """An empty group must not multiply a counted range down to zero."""

        with self.assertRaises(bracex.ExpansionLimitException):
            bracex.expand("{1..50}{" + "," * 30 + "}", limit=1000)  # 1550 > 1000

    def test_bogus_group_does_not_bypass_limit(self):
        """64 expansions at limit=63 must raise despite bogus group."""

        self.assertEqual(len(bracex.expand("{12..9}{b}{3..6}{e..b}", limit=64)), 64)
        with pytest.raises(bracex.ExpansionLimitException):
            bracex.expand("{12..9}{b}{3..6}{e..b}", limit=63)

    def test_many_commas_do_not_crash_the_interpreter(self):
        """
        A deeply nested `itertools.chain` must not overflow the C stack.

        Run in a child interpreter with a 256 KiB thread stack; an uncatchable
        crash shows up as a negative return code. limit=1 demonstrates that the
        empty-slot count bypass defeats the limit entirely.
        """

        code = textwrap.dedent(
            """
            import threading, bracex
            threading.stack_size(256 * 1024)
            def run():
                try:
                    bracex.expand('{' + ',' * 40000 + '}', limit=1)
                except bracex.ExpansionLimitException:
                    pass
            t = threading.Thread(target=run)
            t.start(); t.join()
            """
        )

        cp = subprocess.run([sys.executable, "-c", code], capture_output=True, timeout=60)
        assert cp.returncode == 0, f"interpreter crashed: returncode={cp.returncode}"

    def test_zero_padded_range_does_not_backtrack(self):
        """Long runs of zeros in a failing range must not cause catastrophic backtracking."""

        zeros = '0' * 2000
        pattern = '{' + zeros + '..' + zeros + '..' + zeros + 'x}'
        start = time.perf_counter()
        self.assertEqual(bracex.expand(pattern), [pattern])
        self.assertLess(time.perf_counter() - start, 1.0)
