"""Lexer: token streams for hand-written cases, literal values compared with Node."""

import random

import pytest

from jsrun.lexer import JSSyntaxError, to_code_units, tokenize
from oracle import bits, needs_node, node, units


def kinds(src):
    return [(t.kind, t.value) for t in tokenize(src)[:-1]]


def test_punctuators_longest_match():
    assert [v for _, v in kinds("a>>>=b>>>c>>d")] == ["a", ">>>=", "b", ">>>", "c", ">>", "d"]
    assert [v for _, v in kinds("x?.y??=z")] == ["x", "?.", "y", "??=", "z"]
    assert [v for _, v in kinds("a?.5:0")] == ["a", "?", 0.5, ":", 0.0]
    assert [v for _, v in kinds("f=(...a)=>a**2")] == ["f", "=", "(", "...", "a", ")", "=>",
                                                       "a", "**", 2.0]


def test_keywords_identifiers_and_escapes():
    toks = tokenize("if (\\u0069f) $x _y café \\u{1d49c}")
    assert [(t.kind, t.value) for t in toks[:-1]] == [
        ("Keyword", "if"), ("Punctuator", "("), ("Identifier", "if"), ("Punctuator", ")"),
        ("Identifier", "$x"), ("Identifier", "_y"), ("Identifier", "café"),
        ("Identifier", "\U0001d49c")]
    assert toks[2].extra["escaped"]
    assert kinds("#priv")[0] == ("PrivateName", "priv")


def test_newlines_and_comments_for_asi():
    toks = tokenize("a /* x\n */ b // c\nc /* d */ d e")
    assert [t.nl_before for t in toks[:-1]] == [False, True, True, False, True]
    assert tokenize("#!/usr/bin/env node\nx")[0].value == "x"
    with pytest.raises(JSSyntaxError, match="unterminated comment"):
        tokenize("/* never ends")


def test_regex_or_division():
    assert kinds("a / b / c")[1] == ("Punctuator", "/")
    assert kinds("x = /ab+c/gi.test(s)")[2] == ("RegExp", ("ab+c", "gi"))
    assert kinds("return /[/]\\//")[1] == ("RegExp", ("[/]\\/", ""))
    assert kinds("(a) / 2")[3] == ("Punctuator", "/")
    assert kinds("a[0] /= 2")[4] == ("Punctuator", "/=")
    assert kinds("typeof /x/")[1][0] == "RegExp"
    with pytest.raises(JSSyntaxError, match="flags"):
        tokenize("/x/gg")
    with pytest.raises(JSSyntaxError, match="unterminated regular"):
        tokenize("x = /abc\n/")


def test_templates_nest_with_braces():
    toks = tokenize("`a${ {b: `c${d}`}.b }e`")
    parts = [(t.kind, t.extra.get("part"), t.value) for t in toks[:-1]]
    assert parts == [
        ("Template", "head", "a"), ("Punctuator", None, "{"), ("Identifier", None, "b"),
        ("Punctuator", None, ":"), ("Template", "head", "c"), ("Identifier", None, "d"),
        ("Template", "tail", ""), ("Punctuator", None, "}"), ("Punctuator", None, "."),
        ("Identifier", None, "b"), ("Template", "tail", "e")]


@pytest.mark.parametrize("src", ["3in x", "1e", "0x", "1__0", "1_", "0_1", "08_1", "1.5n",
                                 "01n", "'abc", "'a\nb'", "`abc", "\\u00", "@#", "5.toString",
                                 "'\\x4'", "1e+"])
def test_errors(src):
    with pytest.raises(JSSyntaxError):
        tokenize(src)


def test_code_units():
    pair = chr(0xD83D) + chr(0xDE00)  # UTF-16 surrogate pair for U+1F600
    emoji = chr(0x1F600)
    assert to_code_units("a" + emoji) == "a" + pair
    assert kinds("'" + emoji + "'") == [("String", pair)]
    assert kinds(r"'\u{1F600}'") == [("String", pair)]


# differential checks of literal values against Node


def random_string_literal(rng):
    q = rng.choice("'\"")
    parts = []
    for _ in range(rng.randint(0, 8)):
        r = rng.random()
        if r < 0.4:
            parts.append(rng.choice(["a", "Z", " ", "é", "\U0001F600", " ", "$", "`"]))
        elif r < 0.9:
            parts.append(rng.choice([
                "\\n", "\\t", "\\b", "\\v", "\\f", "\\r", "\\0", "\\x41", "\\xff", "\\u00e9",
                "\\u{1F600}", "\\u{0}", "\\uD83D\\uDE00", "\\uD83D", "\\'", '\\"', "\\\\",
                "\\a", "\\q", "\\\n", "\\\r\n", "\\ ", "\\1", "\\12", "\\123", "\\377",
                "\\400", "\\08", "\\8", "\\9", "\\7a", "\\00", "\\000"]))
        else:
            other = '"' if q == "'" else "'"
            parts.append(rng.choice([other, "\\" + q]))  # the same quote must be escaped
    return q + "".join(parts) + q


def random_number_literal(rng):
    return rng.choice([
        str(rng.randint(0, 10**rng.randint(1, 30))),
        f"{rng.randint(0, 999)}.{rng.randint(0, 10**8)}e{rng.choice(['', '+', '-'])}{rng.randint(0, 330)}",
        f".{rng.randint(0, 10**6)}",
        f"{rng.randint(1, 9)}_{rng.randint(100, 999)}_{rng.randint(100, 999)}",
        "0x" + format(rng.getrandbits(rng.randint(1, 80)), "x"),
        "0b" + format(rng.getrandbits(rng.randint(1, 70)), "b"),
        "0o" + format(rng.getrandbits(rng.randint(1, 70)), "o"),
        "0" + format(rng.getrandbits(rng.randint(1, 30)), "o"),  # legacy octal
        "0" + str(rng.randint(8, 9)) + str(rng.randint(0, 999)),  # 089...
        "08.5", "09e2",
        str(rng.randint(0, 10**30)) + "n", "0x" + format(rng.getrandbits(90), "x") + "n",
    ])


@needs_node
def test_literal_values_match_node():
    rng = random.Random(3)
    srcs = [random_string_literal(rng) for _ in range(1500)]
    srcs += [random_number_literal(rng) for _ in range(1500)]
    want = node([["literal", s] for s in srcs])
    for s, w in zip(srcs, want):
        if isinstance(w, str):  # Node rejected it
            with pytest.raises(JSSyntaxError):
                tokenize(s)
            continue
        toks = tokenize(s)
        assert len(toks) == 2, s
        t = toks[0]
        if "string" in w:
            assert t.kind == "String" and units(t.value) == w["string"], s
        elif "bigint" in w:
            assert t.kind == "BigInt" and str(t.value) == w["bigint"], s
        else:
            assert t.kind == "Numeric" and bits(t.value) == w["number"], s


@needs_node
def test_template_cooked_and_raw_match_node():
    cases = ["`a\\nb`", "`\\u{1F600}x`", "`\\xZZ`", "`\\01`", "`\\8`", "`a\r\nb\rc`",
             "`\\\r\n`", "`${1}\\u`", "`x${2}y${3}z`", "`\\``", "`$`", "`$\\{`", "`\U0001F600`"]
    want = node([["template", c] for c in cases])
    for src, (cooked, raw) in zip(cases, want):
        toks = [t for t in tokenize(src) if t.kind == "Template"]
        assert [None if t.value is None else units(t.value) for t in toks] == cooked, src
        assert [units(t.extra["raw"]) for t in toks] == raw, src
