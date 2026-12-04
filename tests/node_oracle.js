// Reads a JSON list of tasks on stdin and prints Node's answers as JSON.
// Doubles travel as 16-hex-digit bit patterns so no precision is lost.
"use strict";

function fromHex(h) {
  const v = new DataView(new ArrayBuffer(8));
  v.setBigUint64(0, BigInt("0x" + h));
  return v.getFloat64(0);
}

function toHex(x) {
  if (Number.isNaN(x)) return "nan";
  const v = new DataView(new ArrayBuffer(8));
  v.setFloat64(0, x);
  return v.getBigUint64(0).toString(16).padStart(16, "0");
}

function units(s) {
  const out = [];
  for (let i = 0; i < s.length; i++) out.push(s.charCodeAt(i));
  return out;
}

function run(task) {
  const [op, a, b] = task;
  try {
    switch (op) {
      case "toString": return String(fromHex(a));
      case "toFixed": return fromHex(a).toFixed(b);
      case "toExponential": return fromHex(a).toExponential(b === null ? undefined : b);
      case "toPrecision": return fromHex(a).toPrecision(b === null ? undefined : b);
      case "Number": return toHex(Number(a));
      case "parseFloat": return toHex(parseFloat(a));
      case "literal": {  // evaluate one literal in sloppy mode
        const v = (0, eval)("(" + a + ")");
        if (typeof v === "string") return { string: units(v) };
        if (typeof v === "bigint") return { bigint: v.toString() };
        return { number: toHex(v) };
      }
      case "template": {  // cooked strings and raw strings of a tagged template
        const tag = (s) => [s.map((x) => (x === undefined ? null : units(x))), s.raw.map(units)];
        return new Function("tag", "return tag" + a)(tag);  // Function bodies are sloppy mode
      }
      case "syntax": {  // does the source parse?
        try { new Function(a); return "ok"; } catch (e) { return e.name; }
      }
    }
  } catch (e) {
    return "!" + e.name;
  }
  return "!unknown op";
}

let input = "";
process.stdin.on("data", (d) => (input += d));
process.stdin.on("end", () => {
  process.stdout.write(JSON.stringify(JSON.parse(input).map(run)));
});
