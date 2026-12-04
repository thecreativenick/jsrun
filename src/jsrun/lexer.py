"""ECMAScript lexer (ES2023 lexical grammar).

Strings are kept the way JS sees them: as UTF-16 code units, so "\\u{1F600}" and a literal
emoji both become a surrogate pair and string length counts code units.

Regex vs division ("/" is ambiguous) is decided from the previous token for now; the parser
will later drive the lexer with the right goal symbol.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass, field

from .numconv import is_js_whitespace

LINE_TERMINATORS = "\n\r  "

KEYWORDS = {
    "await", "break", "case", "catch", "class", "const", "continue", "debugger", "default",
    "delete", "do", "else", "enum", "export", "extends", "false", "finally", "for", "function",
    "if", "import", "in", "instanceof", "new", "null", "return", "super", "switch", "this",
    "throw", "true", "try", "typeof", "var", "void", "while", "with", "yield",
}

PUNCTUATORS = sorted("""
>>>= ... === !== **= <<= >>= >>> &&= ||= ??=
=> == != <= >= && || ?? ?. ++ -- += -= *= /= %= &= |= ^= << >> **
{ } ( ) [ ] ; , < > + - * / % & | ^ ! ~ ? : = . @
""".split(), key=len, reverse=True)

# after these tokens a "/" starts a regular expression
_REGEX_AFTER_KEYWORDS = {"return", "typeof", "case", "do", "else", "in", "instanceof", "new",
                         "delete", "void", "throw", "yield", "await", "of"}


class JSSyntaxError(SyntaxError):
    def __init__(self, msg: str, line: int, col: int):
        super().__init__(f"{msg} ({line}:{col})")
        self.line, self.col = line, col


@dataclass
class Token:
    kind: str  # Identifier Keyword Punctuator Numeric BigInt String Template RegExp
    #            PrivateName EOF
    value: object
    raw: str
    start: int
    end: int
    line: int
    col: int
    nl_before: bool = False
    extra: dict = field(default_factory=dict)


def to_code_units(s: str) -> str:
    """Python str (code points) -> str of UTF-16 code units."""
    out = []
    for ch in s:
        cp = ord(ch)
        if cp > 0xFFFF:
            cp -= 0x10000
            out.append(chr(0xD800 + (cp >> 10)))
            out.append(chr(0xDC00 + (cp & 0x3FF)))
        else:
            out.append(ch)
    return "".join(out)


def _id_start(ch: str) -> bool:
    return ch in "$_" or (ch.isidentifier() and unicodedata.category(ch) != "Pc")


def _id_part(ch: str) -> bool:
    return ch in "$‌‍" or ("a" + ch).isidentifier()


class Lexer:
    def __init__(self, src: str):
        self.src = src
        self.i = 0
        self.line = 1
        self.line_start = 0
        self.tokens: list[Token] = []
        self.template_depths: list[int] = []  # brace depth at each open ${
        self.brace_depth = 0

    def error(self, msg: str, at: int | None = None):
        at = self.i if at is None else at
        line = self.src.count("\n", 0, at) + 1
        col = at - (self.src.rfind("\n", 0, at) + 1) + 1
        raise JSSyntaxError(msg, line, col)

    def peek(self, k=0) -> str:
        j = self.i + k
        return self.src[j] if j < len(self.src) else ""

    # whitespace and comments

    def skip_trivia(self) -> bool:
        """Skip whitespace and comments. Returns True if a line terminator was crossed."""
        nl = False
        src = self.src
        if self.i == 0 and src.startswith("#!"):
            while self.i < len(src) and src[self.i] not in LINE_TERMINATORS:
                self.i += 1
        while self.i < len(src):
            ch = src[self.i]
            if ch in LINE_TERMINATORS:
                nl = True
                self.i += 1
            elif is_js_whitespace(ch):
                self.i += 1
            elif src.startswith("//", self.i):
                while self.i < len(src) and src[self.i] not in LINE_TERMINATORS:
                    self.i += 1
            elif src.startswith("/*", self.i):
                end = src.find("*/", self.i + 2)
                if end < 0:
                    self.error("unterminated comment")
                if any(c in LINE_TERMINATORS for c in src[self.i:end]):
                    nl = True
                self.i = end + 2
            else:
                break
        return nl

    def regex_allowed(self) -> bool:
        if not self.tokens:
            return True
        t = self.tokens[-1]
        if t.kind == "Punctuator":
            return t.value not in (")", "]", "}")
        if t.kind == "Keyword":
            return t.value in _REGEX_AFTER_KEYWORDS
        return t.kind == "Template" and t.extra.get("part") in ("head", "middle")

    # main loop

    def tokenize(self) -> list[Token]:
        while True:
            nl = self.skip_trivia()
            start = self.i
            if self.i >= len(self.src):
                self.tokens.append(self._tok("EOF", None, start, nl))
                return self.tokens
            ch = self.src[self.i]
            if ch == "}" and self.template_depths and self.template_depths[-1] == self.brace_depth:
                self.template_depths.pop()
                self.i += 1
                tok = self.template(start, nl, continuing=True)
            elif ch in "\"'":
                tok = self.string(start, nl)
            elif ch == "`":
                self.i += 1
                tok = self.template(start, nl, continuing=False)
            elif ch.isdigit() and ch.isascii() or (ch == "." and self.peek(1).isdigit()
                                                  and self.peek(1).isascii()):
                tok = self.number(start, nl)
            elif ch == "#":
                self.i += 1
                name = self.identifier_name()
                if not name:
                    self.error("invalid or unexpected token")
                tok = self._tok("PrivateName", name, start, nl)
            elif _id_start(ch) or ch == "\\":
                name, escaped = self.identifier_name(return_escaped=True)
                kind = "Keyword" if name in KEYWORDS and not escaped else "Identifier"
                tok = self._tok(kind, name, start, nl)
                tok.extra["escaped"] = escaped
            elif ch == "/" and self.regex_allowed():
                tok = self.regex(start, nl)
            else:
                tok = self.punctuator(start, nl)
            self.tokens.append(tok)

    def _tok(self, kind, value, start, nl) -> Token:
        line = self.src.count("\n", 0, start) + 1
        col = start - (self.src.rfind("\n", 0, start) + 1) + 1
        return Token(kind, value, self.src[start:self.i], start, self.i, line, col, nl)

    def punctuator(self, start, nl) -> Token:
        for p in PUNCTUATORS:
            if self.src.startswith(p, self.i):
                if p == "?." and self.peek(2).isdigit():
                    continue  # a?.5:0 is a conditional
                self.i += len(p)
                if p == "{":
                    self.brace_depth += 1
                elif p == "}":
                    self.brace_depth -= 1
                return self._tok("Punctuator", p, start, nl)
        self.error(f"invalid or unexpected token {self.src[self.i]!r}")

    # identifiers

    def identifier_name(self, return_escaped=False):
        out = []
        escaped = False
        first = True
        while self.i < len(self.src):
            ch = self.src[self.i]
            if ch == "\\":
                if self.peek(1) != "u":
                    self.error("invalid Unicode escape sequence")
                self.i += 2
                cp = self.unicode_escape_body()
                c = chr(cp)
                if not (_id_start(c) if first else _id_part(c)):
                    self.error("invalid Unicode escape sequence")
                out.append(c)
                escaped = True
            elif (_id_start(ch) if first else _id_part(ch)):
                out.append(ch)
                self.i += 1
            else:
                break
            first = False
        name = "".join(out)
        return (name, escaped) if return_escaped else name

    def unicode_escape_body(self) -> int:
        """After "\\u": XXXX or {X...}. Returns the code point."""
        if self.peek() == "{":
            end = self.src.find("}", self.i)
            hexd = self.src[self.i + 1:end] if end > 0 else ""
            if not hexd or any(c not in "0123456789abcdefABCDEF" for c in hexd) \
                    or int(hexd, 16) > 0x10FFFF:
                self.error("invalid Unicode escape sequence")
            self.i = end + 1
            return int(hexd, 16)
        hexd = self.src[self.i:self.i + 4]
        if len(hexd) < 4 or any(c not in "0123456789abcdefABCDEF" for c in hexd):
            self.error("invalid Unicode escape sequence")
        self.i += 4
        return int(hexd, 16)

    # numbers

    def digits(self, allowed: str, sep_ok=True) -> str:
        out = []
        while self.i < len(self.src):
            ch = self.src[self.i]
            if ch in allowed:
                out.append(ch)
                self.i += 1
            elif ch == "_" and sep_ok:
                if not out or self.peek(1) not in allowed or not self.peek(1):
                    self.error("numeric separators are only allowed between digits")
                self.i += 1
            else:
                break
        return "".join(out)

    def number(self, start, nl) -> Token:
        src = self.src
        dec = "0123456789"
        ch, nxt = src[self.i], self.peek(1)
        kind, value = "Numeric", None
        legacy = False
        if ch == "0" and nxt == "_":
            self.error("numeric separators are not allowed after a leading 0")
        if ch == "0" and nxt in "xXoObB" and nxt:
            base = {"x": 16, "o": 8, "b": 2}[nxt.lower()]
            self.i += 2
            allowed = {16: "0123456789abcdefABCDEF", 8: "01234567", 2: "01"}[base]
            d = self.digits(allowed)
            if not d:
                self.error("invalid or unexpected token")
            if self.peek() == "n":
                self.i += 1
                kind, value = "BigInt", int(d, base)
            else:
                value = _int_to_double(int(d, base))
        elif ch == "0" and nxt.isdigit() and nxt.isascii():
            # legacy octal (017) or NonOctalDecimalIntegerLiteral (089), sloppy mode only
            j = self.i + 1
            while j < len(src) and src[j].isdigit() and src[j].isascii():
                j += 1
            body = src[self.i + 1:j]
            if src[j:j + 1] == "_":
                self.error("numeric separators are not allowed in legacy octal literals")
            if all(c in "01234567" for c in body):
                self.i = j
                value = float(int(body, 8))
            else:
                self.i = j
                text = "0" + body
                if self.peek() == ".":
                    self.i += 1
                    text += "." + self.digits(dec, sep_ok=False)
                text += self.exponent_part()
                value = float(text)
            kind = "Numeric"
            legacy = True
        else:
            text = self.digits(dec) if ch != "." else ""
            is_int = True
            if self.peek() == "n" and text and not (text.startswith("0") and len(text) > 1):
                self.i += 1
                kind, value = "BigInt", int(text)
            else:
                if self.peek() == ".":
                    self.i += 1
                    is_int = False
                    if self.peek() == "_":
                        self.error("numeric separators are only allowed between digits")
                    text += "." + self.digits(dec)
                exp = self.exponent_part()
                value = float((text or "0") + exp) if text != "." else None
                if value is None:
                    self.error("invalid or unexpected token")
        # the next character may not start an identifier or be a digit
        nxt = self.peek()
        if nxt and (_id_start(nxt) or nxt == "\\" or (nxt.isdigit() and nxt.isascii())):
            self.error("invalid or unexpected token")
        tok = self._tok(kind, value, start, nl)
        tok.extra["legacy_octal"] = legacy
        return tok

    def exponent_part(self) -> str:
        if self.peek() in ("e", "E") and self.peek():
            save = self.i
            self.i += 1
            sign = ""
            if self.peek() in ("+", "-") and self.peek():
                sign = self.peek()
                self.i += 1
            d = self.digits("0123456789")
            if not d:
                self.i = save
                self.error("invalid or unexpected token")
            return "e" + sign + d
        return ""

    # strings

    def escape(self, in_template: bool) -> str | None:
        """After a backslash. Returns cooked code units; None means "not cookable" (only
        possible in templates, where the cooked value is then undefined)."""
        src = self.src
        ch = self.peek()
        if not ch:
            self.error("unterminated string")
        self.i += 1
        simple = {"b": "\b", "f": "\f", "n": "\n", "r": "\r", "t": "\t", "v": "\v"}
        if ch in simple:
            return simple[ch]
        if ch == "\r":
            if self.peek() == "\n":
                self.i += 1
            return ""
        if ch in LINE_TERMINATORS:
            return ""
        if ch == "x":
            hexd = src[self.i:self.i + 2]
            if len(hexd) < 2 or any(c not in "0123456789abcdefABCDEF" for c in hexd):
                if in_template:
                    return None
                self.error("invalid hexadecimal escape sequence")
            self.i += 2
            return chr(int(hexd, 16))
        if ch == "u":
            save = self.i
            try:
                cp = self.unicode_escape_body()
            except JSSyntaxError:
                if in_template:
                    self.i = save
                    return None
                raise
            return to_code_units(chr(cp))
        if ch == "0" and not (self.peek().isdigit() and self.peek().isascii()):
            return "\0"
        if ch in "01234567":
            if in_template:
                return None
            # legacy octal escape: up to three digits, value <= 0o377
            digits = ch
            limit = 3 if ch in "0123" else 2
            while len(digits) < limit and self.peek() in "01234567" and self.peek():
                digits += self.peek()
                self.i += 1
            return chr(int(digits, 8))
        if ch in "89":
            return None if in_template else ch
        return to_code_units(ch)

    def string(self, start, nl) -> Token:
        quote = self.src[self.i]
        self.i += 1
        out = []
        while True:
            if self.i >= len(self.src):
                self.error("unterminated string", start)
            ch = self.src[self.i]
            if ch == quote:
                self.i += 1
                break
            if ch in "\n\r":  # U+2028/2029 are allowed in string literals since ES2019
                self.error("unterminated string", start)
            if ch == "\\":
                self.i += 1
                out.append(self.escape(in_template=False))
            else:
                out.append(to_code_units(ch))
                self.i += 1
        return self._tok("String", "".join(out), start, nl)

    def template(self, start, nl, continuing: bool) -> Token:
        cooked, raw = [], []
        invalid = False
        while True:
            if self.i >= len(self.src):
                self.error("unterminated template literal", start)
            ch = self.src[self.i]
            if ch == "`":
                self.i += 1
                part = "tail" if continuing else "full"
                break
            if ch == "$" and self.peek(1) == "{":
                self.i += 2
                self.template_depths.append(self.brace_depth)
                part = "middle" if continuing else "head"
                break
            if ch == "\\":
                s = self.i
                self.i += 1
                c = self.escape(in_template=True)
                if c is None:
                    invalid = True
                    # skip the rest of the bad escape like the spec's NotEscapeSequence
                    self.i = max(self.i, s + 2)
                else:
                    cooked.append(c)
                raw.append(self.src[s:self.i].replace("\r\n", "\n").replace("\r", "\n"))
                continue
            if ch == "\r":  # CR and CRLF become LF in both cooked and raw
                self.i += 2 if self.peek(1) == "\n" else 1
                cooked.append("\n")
                raw.append("\n")
                continue
            cooked.append(to_code_units(ch))
            raw.append(to_code_units(ch))
            self.i += 1
        tok = self._tok("Template", None if invalid else "".join(cooked), start, nl)
        tok.extra["part"] = part
        tok.extra["raw"] = "".join(raw)
        return tok

    def regex(self, start, nl) -> Token:
        self.i += 1
        in_class = False
        body_start = self.i
        while True:
            if self.i >= len(self.src) or self.src[self.i] in LINE_TERMINATORS:
                self.error("unterminated regular expression", start)
            ch = self.src[self.i]
            if ch == "\\":
                nxt = self.peek(1)
                if not nxt or nxt in LINE_TERMINATORS:
                    self.error("unterminated regular expression", start)
                self.i += 2
                continue
            if ch == "[":
                in_class = True
            elif ch == "]":
                in_class = False
            elif ch == "/" and not in_class:
                break
            self.i += 1
        body = self.src[body_start:self.i]
        self.i += 1
        flags = self.identifier_name()
        bad = [f for f in flags if f not in "dgimsuyv"] or len(set(flags)) != len(flags) \
            or ("u" in flags and "v" in flags)
        if bad:
            self.error(f"invalid regular expression flags '{flags}'")
        tok = self._tok("RegExp", (body, flags), start, nl)
        return tok


def _int_to_double(n: int) -> float:
    try:
        return float(n)
    except OverflowError:
        return float("inf")


def tokenize(src: str) -> list[Token]:
    return Lexer(src).tokenize()
