"""Number conversions compared with Node on random and hand-picked doubles and strings."""

import math
import random
import struct

import pytest

from jsrun.numconv import (JSRangeError, number_to_string, parse_float, string_to_number,
                           to_exponential, to_fixed, to_precision)
from oracle import bits, from_bits, needs_node, node


def random_doubles(rng, n):
    out = []
    for _ in range(n):
        r = rng.random()
        if r < 0.4:  # any bit pattern: subnormals, huge, tiny, NaN, infinities
            out.append(struct.unpack(">d", rng.getrandbits(64).to_bytes(8, "big"))[0])
        elif r < 0.7:  # "human" numbers with few digits
            out.append(round(rng.uniform(-1e6, 1e6), rng.randint(0, 6)))
        elif r < 0.85:  # halfway cases for rounding: x.5, x.x5, x.xx5 ...
            k = rng.randint(0, 6)
            out.append((rng.randint(0, 10**6) * 10 + 5) / 10 ** (k + 1))
        else:  # around the format switches: 1e21, 1e-7, powers of ten
            mant = rng.choice(["1", "1.0000000000000002", "0.9999999999999999", "5", "1.5"])
            out.append(rng.choice([1, -1]) * float(f"{mant}e{rng.randint(-330, 310)}"))
    return out


EDGES = [0.0, -0.0, math.inf, -math.inf, math.nan, 5e-324, 2.2250738585072014e-308,
         1.7976931348623157e308, 1e21, 9.999999999999999e20, 1e-7, 1e-6, 123456789012345680000.0,
         0.1, 0.5, 1.005, 2.5, 1.45, 25.0, 1.255, 8.345, 1000000000000000128.0, 4.35, 0.000001]


@needs_node
def test_to_string_and_methods_match_node():
    rng = random.Random(1)
    xs = EDGES + random_doubles(rng, 3000)
    tasks, ours = [], []
    for x in xs:
        tasks.append(["toString", bits(x).replace("nan", "7ff8000000000000")])
        ours.append(number_to_string(x))
        f = rng.choice([0, 1, 2, 3, 5, 10, 20, rng.randint(0, 100)])
        tasks.append(["toFixed", bits(x).replace("nan", "7ff8000000000000"), f])
        ours.append(to_fixed(x, f))
        e = rng.choice([None, 0, 1, 3, 10, rng.randint(0, 100)])
        tasks.append(["toExponential", bits(x).replace("nan", "7ff8000000000000"), e])
        ours.append(to_exponential(x, e))
        p = rng.choice([None, 1, 2, 5, 15, 21, rng.randint(1, 100)])
        tasks.append(["toPrecision", bits(x).replace("nan", "7ff8000000000000"), p])
        ours.append(to_precision(x, p))
    want = node(tasks)
    mismatches = [(t, o, w) for t, o, w in zip(tasks, ours, want) if o != w]
    assert not mismatches, mismatches[:10]


def random_numeric_strings(rng, n):
    pieces = ["", " ", "\t", "\n", " ", "﻿", " ", "　"]
    bodies = []
    for _ in range(n):
        r = rng.random()
        if r < 0.5:
            digits = "".join(rng.choice("0123456789") for _ in range(rng.randint(1, 25)))
            frac = "".join(rng.choice("0123456789") for _ in range(rng.randint(0, 25)))
            s = rng.choice(["", "+", "-"]) + digits
            if rng.random() < 0.6:
                s += "." + frac
            if rng.random() < 0.4:
                s += rng.choice("eE") + rng.choice(["", "+", "-"]) + str(rng.randint(0, 400))
        elif r < 0.7:
            base = rng.choice(["0x", "0X", "0o", "0b"])
            alphabet = {"0x": "0123456789abcdefABCDEF", "0X": "0123456789abcdef",
                        "0o": "01234567", "0b": "01"}[base]
            s = base + "".join(rng.choice(alphabet) for _ in range(rng.randint(1, 300)))
        else:
            s = rng.choice(["", ".", "1.", ".5", "+.5", "-.", "1e", "1e+", "e5", "Infinity",
                            "-Infinity", "+Infinity", "infinity", "inf", "NaN", "1_000",
                            "0x", "-0x10", "+0b1", "1n", "0.0.1", "1e5.5", "00012", "-0",
                            "12abc", "0b102", "Infinityx", "  -0.0e0  ", "5e-324", "3e-324",
                            "2.4703282292062328e-324", "1.7976931348623158e308",
                            "1.7976931348623159e308", "9007199254740993"])
        bodies.append(rng.choice(pieces) + s + rng.choice(pieces))
    return bodies


@needs_node
def test_string_to_number_and_parse_float_match_node():
    rng = random.Random(2)
    strs = random_numeric_strings(rng, 3000)
    tasks = [["Number", s] for s in strs] + [["parseFloat", s] for s in strs]
    ours = [bits(string_to_number(s)) for s in strs] + [bits(parse_float(s)) for s in strs]
    want = node(tasks)
    mismatches = [(t, o, w) for t, o, w in zip(tasks, ours, want) if o != w]
    assert not mismatches, mismatches[:10]


def test_known_values():
    assert number_to_string(1e21) == "1e+21"
    assert number_to_string(123456789012345680000.0) == "123456789012345680000"
    assert number_to_string(1e-7) == "1e-7"
    assert number_to_string(0.000001) == "0.000001"
    assert number_to_string(-0.0) == "0"
    assert number_to_string(1.5e-10) == "1.5e-10"
    assert to_fixed(1.005, 2) == "1.00"  # 1.005 is really 1.00499999999999989...
    assert to_fixed(-0.0000001, 2) == "-0.00"
    assert to_fixed(1e21, 2) == "1e+21"
    assert to_exponential(25.0, 0) == "3e+1"  # tie: the larger n wins
    assert to_exponential(123.456) == "1.23456e+2"
    assert to_precision(0.0, 3) == "0.00"
    assert to_precision(123456.0, 2) == "1.2e+5"
    assert to_precision(0.00000123, 2) == "0.0000012"
    assert to_precision(1e-7, 1) == "1e-7"
    assert string_to_number("  0x1F ") == 31
    assert math.isnan(string_to_number("1_0"))
    assert math.copysign(1, string_to_number("-0")) == -1
    assert string_to_number("") == 0 and string_to_number(" \n ") == 0
    assert parse_float("3.14abc") == 3.14 and math.isnan(parse_float("abc"))
    assert from_bits(bits(5e-324)) == 5e-324


@pytest.mark.parametrize("fn,arg", [(to_fixed, 101), (to_fixed, -1), (to_exponential, 101),
                                    (to_precision, 0), (to_precision, 101),
                                    (to_fixed, math.inf)])
def test_range_errors(fn, arg):
    with pytest.raises(JSRangeError):
        fn(1.5, arg)
