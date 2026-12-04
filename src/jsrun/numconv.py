"""Number <-> String conversions exactly as ECMAScript specifies them.

- number_to_string: Number::toString (shortest round-trip digits, JS layout rules)
- to_fixed, to_exponential, to_precision: Number.prototype methods, computed exactly from the
  double's rational value (ties pick the larger n, as the spec says)
- string_to_number: StringToNumber (the Number("...") conversion)
- parse_float: the global parseFloat

Python floats are IEEE 754 doubles, so float() and repr() give correctly rounded values and
shortest digits; the JS-specific layout and grammar are done here.
"""

from __future__ import annotations

import math
import re
import sys
import unicodedata

# WhiteSpace and LineTerminator code points (ECMA-262 12.2, 12.3)
_LINE_TERMINATORS = "\n\r  "
_EXTRA_WS = "\t\v\f  ﻿"


def is_js_whitespace(ch: str) -> bool:
    return ch in _EXTRA_WS or ch in _LINE_TERMINATORS or unicodedata.category(ch) == "Zs"


def _trim(s: str) -> str:
    i, j = 0, len(s)
    while i < j and is_js_whitespace(s[i]):
        i += 1
    while j > i and is_js_whitespace(s[j - 1]):
        j -= 1
    return s[i:j]


class JSRangeError(ValueError):
    pass


# shortest digits


def shortest_digits(x: float) -> tuple[str, int]:
    """For finite x > 0: (s, n) with s the shortest digit string and x == 0.s * 10**n."""
    r = repr(x)
    mant, _, exp = r.partition("e")
    e = int(exp) if exp else 0
    intpart, _, frac = mant.partition(".")
    digits = (intpart + frac).lstrip("0")
    lead_zeros = len(intpart + frac) - len((intpart + frac).lstrip("0"))
    n = len(intpart) + e - lead_zeros
    digits = digits.rstrip("0") or "0"
    return digits, n


def number_to_string(x: float) -> str:
    if math.isnan(x):
        return "NaN"
    if x == 0:
        return "0"
    if x < 0:
        return "-" + number_to_string(-x)
    if math.isinf(x):
        return "Infinity"
    s, n = shortest_digits(x)
    k = len(s)
    if k <= n <= 21:
        return s + "0" * (n - k)
    if 0 < n <= 21:
        return s[:n] + "." + s[n:]
    if -6 < n <= 0:
        return "0." + "0" * (-n) + s
    e = n - 1
    sign = "+" if e >= 0 else "-"
    if k == 1:
        return f"{s}e{sign}{abs(e)}"
    return f"{s[0]}.{s[1:]}e{sign}{abs(e)}"


# exact rounding helpers


def _round_half_up(num: int, den: int) -> int:
    """round(num/den) for num, den >= 0, with ties going to the larger integer."""
    return (2 * num + den) // (2 * den)


def _floor_log10(num: int, den: int) -> int:
    """floor(log10(num/den)) for num/den > 0, exactly."""
    def at_least(e: int) -> bool:  # num/den >= 10**e
        return num >= den * 10 ** e if e >= 0 else num * 10 ** (-e) >= den

    e = len(str(num)) - len(str(den))  # off by at most one
    while not at_least(e):
        e -= 1
    while at_least(e + 1):
        e += 1
    return e


def _scaled(num: int, den: int, power: int) -> tuple[int, int]:
    """num/den * 10**power as a fraction."""
    return (num * 10 ** power, den) if power >= 0 else (num, den * 10 ** (-power))


def _digits_at(x: float, f: int) -> tuple[int, int]:
    """n and e with 10**f <= n < 10**(f+1) and n * 10**(e-f) closest to x (ties: larger)."""
    num, den = x.as_integer_ratio()
    e = _floor_log10(num, den)
    n = _round_half_up(*_scaled(num, den, f - e))
    if n >= 10 ** (f + 1):
        n //= 10  # rounding carried into a new digit: 9.99 -> 10.0
        e += 1
    return n, e


def _check_digits(f) -> int:
    if isinstance(f, float):
        if math.isnan(f):
            f = 0
        elif math.isinf(f):
            raise JSRangeError("digits argument must be between 0 and 100")
        f = int(f)  # ToIntegerOrInfinity truncates
    return f


def to_fixed(x: float, fraction_digits=0) -> str:
    f = _check_digits(fraction_digits)
    if not 0 <= f <= 100:
        raise JSRangeError("toFixed() digits argument must be between 0 and 100")
    if not math.isfinite(x):
        return number_to_string(x)
    s = ""
    if x < 0:
        s, x = "-", -x
    if x >= 1e21:
        return s + number_to_string(x)
    num, den = x.as_integer_ratio()
    n = _round_half_up(num * 10 ** f, den)
    m = str(n) if n else "0"
    if f:
        k = len(m)
        if k <= f:
            m = "0" * (f + 1 - k) + m
            k = f + 1
        m = m[:k - f] + "." + m[k - f:]
    return s + m


def to_exponential(x: float, fraction_digits=None) -> str:
    f = _check_digits(fraction_digits) if fraction_digits is not None else None
    if not math.isfinite(x):
        return number_to_string(x)
    if f is not None and not 0 <= f <= 100:
        raise JSRangeError("toExponential() argument must be between 0 and 100")
    s = ""
    if x < 0:
        s, x = "-", -x
    if x == 0:
        m, e = "0" * ((f or 0) + 1), 0
        f = f or 0
    elif f is None:
        digits, n = shortest_digits(x)
        m, e, f = digits, n - 1, len(digits) - 1
    else:
        n, e = _digits_at(x, f)
        m = str(n)
    if f:
        m = m[0] + "." + m[1:]
    c = "+" if e >= 0 else "-"
    return f"{s}{m}e{c}{abs(e)}"


def to_precision(x: float, precision=None) -> str:
    if precision is None:
        return number_to_string(x)
    p = _check_digits(precision)
    if not math.isfinite(x):
        return number_to_string(x)
    if not 1 <= p <= 100:
        raise JSRangeError("toPrecision() argument must be between 1 and 100")
    s = ""
    if x < 0:
        s, x = "-", -x
    if x == 0:
        m, e = "0" * p, 0
    else:
        n, e = _digits_at(x, p - 1)
        m = str(n)
        if e < -6 or e >= p:
            if p != 1:
                m = m[0] + "." + m[1:]
            c = "+" if e > 0 else "-"
            return f"{s}{m}e{c}{abs(e)}"
    if e == p - 1:
        return s + m
    if e >= 0:
        return s + m[:e + 1] + "." + m[e + 1:]
    return s + "0." + "0" * (-(e + 1)) + m


# string -> number

_DECIMAL = re.compile(r"[+-]?(?:\d+\.?\d*(?:[eE][+-]?\d+)?|\.\d+(?:[eE][+-]?\d+)?)", re.ASCII)
_NON_DECIMAL = re.compile(r"0(?:[xX][0-9a-fA-F]+|[oO][0-7]+|[bB][01]+)", re.ASCII)


def _int_to_double(n: int) -> float:
    try:
        return float(n)  # correctly rounded, ties to even
    except OverflowError:
        return math.inf


def _decimal_to_double(text: str) -> float:
    try:
        return float(text)
    except OverflowError:  # not raised by float(str) in CPython, kept for safety
        return -math.inf if text.startswith("-") else math.inf


def string_to_number(s: str) -> float:
    t = _trim(s)
    if t == "":
        return 0.0
    if t in ("Infinity", "+Infinity"):
        return math.inf
    if t == "-Infinity":
        return -math.inf
    if _NON_DECIMAL.fullmatch(t):
        base = {"x": 16, "o": 8, "b": 2}[t[1].lower()]
        return _int_to_double(int(t[2:], base))
    if _DECIMAL.fullmatch(t):
        return _decimal_to_double(t)
    return math.nan


def parse_float(s: str) -> float:
    i = 0
    while i < len(s) and is_js_whitespace(s[i]):
        i += 1
    t = s[i:]
    for word, val in (("Infinity", math.inf), ("+Infinity", math.inf),
                      ("-Infinity", -math.inf)):
        if t.startswith(word):
            return val
    m = _DECIMAL.match(t)
    if not m:
        return math.nan
    return _decimal_to_double(m.group())


assert sys.float_info.mant_dig == 53  # IEEE 754 binary64
