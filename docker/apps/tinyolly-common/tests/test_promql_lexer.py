import pytest

from tinyolly_common.promql.errors import PromQLError
from tinyolly_common.promql.lexer import Token, tokenize


def toks(text):
    return [(t.kind, t.value) for t in tokenize(text)]


def test_selector_and_range():
    assert toks('rate(a:b_total{x="1",y!~\'z.*\'}[5m])') == [
        ("IDENT", "rate"), ("OP", "("), ("IDENT", "a:b_total"), ("OP", "{"), ("IDENT", "x"), ("OP", "="),
        ("STRING", "1"), ("OP", ","), ("IDENT", "y"), ("OP", "!~"), ("STRING", "z.*"), ("OP", "}"), ("OP", "["),
        ("DURATION", 300.0), ("OP", "]"), ("OP", ")"), ("EOF", None)]


@pytest.mark.parametrize("text,seconds", [("30s", 30), ("1h30m", 5400), ("500ms", 0.5), ("2d", 172800),
                                          ("1w", 604800), ("1y", 31536000), ("1m30s", 90)])
def test_durations(text, seconds):
    assert toks(text)[0] == ("DURATION", float(seconds))


@pytest.mark.parametrize("text,value", [("1", 1.0), ("0.95", 0.95), (".5", 0.5), ("1e3", 1000.0),
                                        ("2.5E-1", 0.25), ("0x1F", 31.0)])
def test_numbers(text, value):
    assert toks(text) == [("NUMBER", value), ("EOF", None)]


@pytest.mark.parametrize("op", ["==", "!=", "=~", "!~", ">=", "<=", "=", ">", "<", "+", "-", "*", "/", "%", "^",
                                "@", ":", "(", ")", "{", "}", "[", "]", ","])
def test_operators(op):
    assert toks(f"a {op} b")[1] == ("OP", op)


def test_subquery_colon_inside_brackets():
    assert [t.value for t in tokenize("a[5m:1m]")] == ["a", "[", 300.0, ":", 60.0, "]", None]


def test_string_escapes_and_raw_strings():
    assert toks(r'"a\"b\\c\n\t"')[0] == ("STRING", 'a"b\\c\n\t')
    assert toks(r"'it\'s'")[0] == ("STRING", "it's")
    assert toks(r"`a\.b`")[0] == ("STRING", r"a\.b")
    assert toks(r'"é\x41"')[0] == ("STRING", "éA")
    assert toks('"héllo"')[0] == ("STRING", "héllo")


def test_comments_whitespace_and_positions():
    t = tokenize("  a # comment\n + 1")
    assert [(x.value, x.pos) for x in t] == [("a", 2), ("+", 15), (1.0, 17), (None, 18)]
    assert isinstance(t[0], Token)


@pytest.mark.parametrize("bad", ['"unterminated', "'x\n'", r'"\q"', r'"\x4"', "`open", "$x", "a ? b", "5mm", "1.2.3",
                                 "12abc", "!", "~", "1m2", "é", r'"\UFFFFFFFF"'])
def test_bad_input(bad):
    with pytest.raises(PromQLError):
        tokenize(bad)
