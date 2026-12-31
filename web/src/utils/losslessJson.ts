/**
 * Certificates are hashed over Python's `json.dumps(payload, sort_keys=True, ensure_ascii=False)`.
 * `JSON.parse` turns `100.0` into `100`, which changes the hash, so numbers are kept exactly as written.
 */
export class NumberLexeme {
  readonly raw: string;
  constructor(raw: string) {
    this.raw = raw;
  }
}

export type LosslessNode = null | boolean | string | NumberLexeme | LosslessNode[] | Map<string, LosslessNode>;

const NUMBER = /-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?/y;
const STRING = /"(?:[^"\\\u0000-\u001f]|\\(?:["\\/bfnrt]|u[0-9a-fA-F]{4}))*"/y;
const SPACE = /[ \t\r\n]*/y;

export function parseLossless(text: string): LosslessNode {
  let pos = 0;

  const match = (re: RegExp): string | null => {
    re.lastIndex = pos;
    const found = re.exec(text);
    if (!found) return null;
    pos = re.lastIndex;
    return found[0];
  };
  const fail = (): never => {
    throw new SyntaxError(`Invalid JSON at position ${pos}`);
  };
  const accept = (ch: string): boolean => {
    match(SPACE);
    if (text[pos] !== ch) return false;
    pos += 1;
    return true;
  };
  const string = (): string => {
    match(SPACE);
    const raw = match(STRING) ?? fail();
    return JSON.parse(raw) as string;
  };
  const value = (): LosslessNode => {
    match(SPACE);
    const ch = text[pos];
    if (ch === '"') return string();
    if (accept("{")) {
      const out = new Map<string, LosslessNode>();
      if (accept("}")) return out;
      do {
        const key = string();
        if (out.has(key)) throw new SyntaxError(`Duplicate JSON key at position ${pos}.`);
        if (!accept(":")) fail();
        out.set(key, value());
      } while (accept(","));
      if (!accept("}")) fail();
      return out;
    }
    if (accept("[")) {
      const out: LosslessNode[] = [];
      if (accept("]")) return out;
      do out.push(value());
      while (accept(","));
      if (!accept("]")) fail();
      return out;
    }
    for (const [word, parsed] of [["true", true], ["false", false], ["null", null]] as const) {
      if (text.startsWith(word, pos)) {
        pos += word.length;
        return parsed;
      }
    }
    return new NumberLexeme(match(NUMBER) ?? fail());
  };

  const root = value();
  match(SPACE);
  if (pos !== text.length) fail();
  return root;
}

function byCodePoint(a: string, b: string): number {
  const x = Array.from(a, (c) => c.codePointAt(0) ?? 0);
  const y = Array.from(b, (c) => c.codePointAt(0) ?? 0);
  for (let i = 0; i < Math.min(x.length, y.length); i++) {
    if (x[i] !== y[i]) return x[i] - y[i];
  }
  return x.length - y.length;
}

export function canonicalStringify(node: LosslessNode, omitKeys: readonly string[] = []): string {
  if (node instanceof NumberLexeme) return node.raw;
  if (Array.isArray(node)) return `[${node.map((v) => canonicalStringify(v)).join(", ")}]`;
  if (node instanceof Map) {
    const keys = [...node.keys()].filter((k) => !omitKeys.includes(k)).sort(byCodePoint);
    return `{${keys.map((k) => `${JSON.stringify(k)}: ${canonicalStringify(node.get(k) ?? null)}`).join(", ")}}`;
  }
  return JSON.stringify(node);
}
