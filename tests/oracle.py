"""Run tasks through Node (the reference engine) in one process per batch."""

import json
import math
import shutil
import struct
import subprocess
from pathlib import Path

import pytest

NODE = shutil.which("node")
SCRIPT = Path(__file__).parent / "node_oracle.js"

needs_node = pytest.mark.skipif(NODE is None, reason="node is not installed")


def node(tasks: list) -> list:
    out = subprocess.run([NODE, str(SCRIPT)], input=json.dumps(tasks), capture_output=True,
                         text=True, encoding="utf-8", check=True, timeout=300)
    return json.loads(out.stdout)


def bits(x: float) -> str:
    if math.isnan(x):
        return "nan"
    return struct.pack(">d", x).hex()


def from_bits(h: str) -> float:
    return struct.unpack(">d", bytes.fromhex(h))[0]


def units(s: str) -> list[int]:
    return [ord(c) for c in s]
