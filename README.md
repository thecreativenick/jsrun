# jsrun

A JavaScript interpreter in pure Python. The goal is real ECMAScript semantics, not "looks like
JS": the same program run on jsrun and on Node prints the same thing, and a growing part of
the official test262 suite passes.

## Status

Early scaffold. Done so far:

- The lexer for the full ES2023 lexical grammar: identifiers with Unicode and escapes,
  keywords, all punctuators (longest match, `?.` vs `?.5`), decimal, hex, octal, binary,
  legacy octal and BigInt literals with numeric separators, strings with every escape form,
  template literals with nested `${ }` and cooked/raw values, regex literals, comments, and
  the "newline before" flag that automatic semicolon insertion needs. Strings are stored as
  UTF-16 code units, the way JS sees them.
- Number conversions exactly as the spec defines them: `Number::toString`, `toFixed`,
  `toExponential`, `toPrecision`, `Number(string)` and `parseFloat`, computed from the exact
  value of the double.
- Differential tests that send thousands of random doubles, strings and literals through
  Node and compare bit for bit.

## Planned milestones

1. Parser to an ESTree-style AST with ASI, the cover grammars for arrow functions and
   destructuring, and early errors. The parser tells the lexer when `/` is a regex.
2. The core interpreter: environments and scoping (var, let, const, TDZ), functions and
   closures, objects with property descriptors, prototypes, and the abstract operations
   (ToPrimitive, ToNumber, equality, `+`).
3. Exceptions, generators and async functions with a job queue (promises in the right order).
4. Built-ins: Object, Function, Array, String, Number, Math, JSON, Error, Map, Set, Symbol,
   and RegExp on top of a backtracking engine.
5. A test262 runner (the suite is BSD licensed and gets uploaded) with a pass-rate page per
   feature directory.

## Success bar

On 500 generated and hand-written programs, jsrun's output is byte-for-byte the same as
Node 22's. At least 60% of test262's language/ tests and 40% of built-ins/ tests pass (no
Intl, no SharedArrayBuffer). A recursive fib(25) runs in under 10 seconds.

## Development

```bash
pip install -e .[dev]
pytest
```

The differential tests need `node` on the PATH and are skipped without it.
