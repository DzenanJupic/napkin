// The expression language shared with the server: math.js syntax without
// implicit multiplication, SI-suffixed literals and a fixed function library.
// Mirrors server/src/napkin/expr.py; both pass conformance/expr.json.
// Reference: docs/expressions.md.

import { NUMBER_RE, SUFFIX_RE, SuffixError, splitSuffix } from './units';

export class ExprError extends Error {
  constructor(readonly detail: string, readonly pos: number | null = null) {
    super(pos === null ? detail : `column ${pos + 1}: ${detail}`);
  }
}

type Fn = (...args: number[]) => number;

const sinc = (x: number) => (x === 0 ? 1 : Math.sin(Math.PI * x) / (Math.PI * x));

/** name -> [min args, max args (null: variadic), implementation] */
export const FUNCTIONS: Record<string, [number, number | null, Fn]> = {
  sin: [1, 1, Math.sin], cos: [1, 1, Math.cos], tan: [1, 1, Math.tan],
  asin: [1, 1, Math.asin], acos: [1, 1, Math.acos], atan: [1, 1, Math.atan],
  atan2: [2, 2, Math.atan2], sinh: [1, 1, Math.sinh], cosh: [1, 1, Math.cosh],
  tanh: [1, 1, Math.tanh], asinh: [1, 1, Math.asinh], acosh: [1, 1, Math.acosh],
  atanh: [1, 1, Math.atanh], exp: [1, 1, Math.exp],
  log: [1, 2, (x, base) => (base === undefined ? Math.log(x) : Math.log(x) / Math.log(base))],
  ln: [1, 1, Math.log], log10: [1, 1, Math.log10], log2: [1, 1, Math.log2],
  sqrt: [1, 1, Math.sqrt], cbrt: [1, 1, Math.cbrt], abs: [1, 1, Math.abs],
  sign: [1, 1, (x) => (x > 0 ? 1 : x < 0 ? -1 : x)],
  floor: [1, 1, Math.floor], ceil: [1, 1, Math.ceil],
  round: [1, 1, (x) => Math.sign(x) * Math.floor(Math.abs(x) + 0.5)],
  min: [1, null, Math.min], max: [1, null, Math.max], pow: [2, 2, Math.pow],
  mod: [2, 2, (x, y) => x - y * Math.floor(x / y)], hypot: [2, 2, Math.hypot],
  step: [1, 1, (x) => (x >= 0 ? 1 : 0)], rect: [1, 1, (x) => (Math.abs(x) <= 0.5 ? 1 : 0)],
  tri: [1, 1, (x) => Math.max(1 - Math.abs(x), 0)], sinc: [1, 1, sinc],
  si: [1, 1, (x) => sinc(x / Math.PI)],
};

export const CONSTANTS: Record<string, number> = { pi: Math.PI, e: Math.E };

const KEYWORDS = new Set(['and', 'or', 'xor', 'not']);

export type Node =
  | { t: 'num'; pos: number; value: number; unit: string | null }
  | { t: 'name'; pos: number; name: string }
  | { t: 'call'; pos: number; name: string; args: Node[] }
  | { t: 'unary'; pos: number; op: string; arg: Node }
  | { t: 'binary'; pos: number; op: string; left: Node; right: Node }
  | { t: 'ternary'; pos: number; cond: Node; then: Node; other: Node };

interface Token {
  kind: 'num' | 'name' | 'op' | 'end';
  text: string;
  pos: number;
  value?: number;
  unit?: string | null;
}

const OPS = ['<=', '>=', '==', '!=', '+', '-', '*', '/', '^', '(', ')', ',', '?', ':', '<', '>'];

const isDigit = (c: string) => c >= '0' && c <= '9';
const isAlpha = (c: string) => /\p{L}/u.test(c);
const isAlnum = (c: string) => /[\p{L}\p{N}]/u.test(c);

export function tokenize(src: string): Token[] {
  const tokens: Token[] = [];
  let i = 0;
  while (i < src.length) {
    const c = src[i];
    if (/\s/.test(c)) {
      i += 1;
      continue;
    }
    if (isDigit(c) || (c === '.' && isDigit(src[i + 1] ?? ''))) {
      NUMBER_RE.lastIndex = i;
      const m = NUMBER_RE.exec(src)!;
      let value = Number(m[0]);
      let j = i + m[0].length;
      let unit: string | null = null;
      SUFFIX_RE.lastIndex = j;
      const s = SUFFIX_RE.exec(src);
      if (s) {
        try {
          const [scale, u] = splitSuffix(s[0]);
          value *= scale;
          unit = u;
        } catch (e) {
          if (e instanceof SuffixError) throw new ExprError(`in \`${src.slice(i, j + s[0].length)}\`: ${e.message}`, i);
          throw e;
        }
        j += s[0].length;
      }
      tokens.push({ kind: 'num', text: src.slice(i, j), pos: i, value, unit });
      i = j;
      continue;
    }
    if (isAlpha(c) || c === '_') {
      let j = i + 1;
      while (j < src.length && (isAlnum(src[j]) || src[j] === '_')) j += 1;
      const word = src.slice(i, j);
      tokens.push({ kind: KEYWORDS.has(word) ? 'op' : 'name', text: word, pos: i });
      i = j;
      continue;
    }
    const op = OPS.find((o) => src.startsWith(o, i));
    if (!op) throw new ExprError(`unexpected character \`${c}\``, i);
    tokens.push({ kind: 'op', text: op, pos: i });
    i += op.length;
  }
  tokens.push({ kind: 'end', text: '', pos: src.length });
  return tokens;
}

const INFIX: Record<string, number> = {
  or: 1, xor: 2, and: 3, '<': 4, '<=': 4, '>': 4, '>=': 4, '==': 4, '!=': 4,
  '+': 5, '-': 5, '*': 6, '/': 6, '^': 8,
};
const PREFIX_POWER = 7; // unary minus binds weaker than ^ (-2^2 = -4)

const describe = (tok: Token) => (tok.kind === 'end' ? 'end of expression' : `\`${tok.text}\``);

function suggest(word: string, options: string[]): string {
  // Closest name by edit distance, like Python's difflib.get_close_matches (n=1).
  let best: string | null = null;
  let bestScore = 0;
  for (const option of options) {
    const score = similarity(word, option);
    if (score > bestScore) {
      best = option;
      bestScore = score;
    }
  }
  return best && bestScore >= 0.6 ? `; did you mean \`${best}\`?` : '';
}

function similarity(a: string, b: string): number {
  const d: number[][] = Array.from({ length: a.length + 1 }, (_, i) => [i, ...Array(b.length).fill(0)]);
  for (let j = 1; j <= b.length; j++) d[0][j] = j;
  for (let i = 1; i <= a.length; i++) {
    for (let j = 1; j <= b.length; j++) {
      d[i][j] = Math.min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
    }
  }
  return 1 - d[a.length][b.length] / Math.max(a.length, b.length, 1);
}

class Parser {
  private tokens: Token[];
  private i = 0;

  constructor(src: string) {
    this.tokens = tokenize(src);
  }

  private get tok(): Token {
    return this.tokens[this.i];
  }

  private next(): Token {
    return this.tokens[this.i++];
  }

  private expect(text: string): Token {
    const tok = this.tok;
    if (tok.text !== text || tok.kind === 'num') throw new ExprError(`expected \`${text}\`, found ${describe(tok)}`, tok.pos);
    return this.next();
  }

  parse(): Node {
    if (this.tok.kind === 'end') throw new ExprError('empty expression', 0);
    const node = this.expr(0);
    const tok = this.tokens[this.i];
    if (tok.kind !== 'end') {
      const hint = tok.kind === 'name' || tok.kind === 'num' || tok.text === '(' ? '; write `*` to multiply' : '';
      throw new ExprError(`unexpected ${describe(tok)}${hint}`, tok.pos);
    }
    return node;
  }

  private expr(minPower: number): Node {
    let left = this.prefix();
    for (;;) {
      const tok = this.tok;
      if (tok.kind !== 'op') break;
      if (tok.text === '?') {
        if (minPower > 0) break;
        this.next();
        const then = this.expr(0);
        this.expect(':');
        const other = this.expr(0);
        left = { t: 'ternary', pos: tok.pos, cond: left, then, other };
        continue;
      }
      const power = INFIX[tok.text];
      if (power === undefined || power <= minPower) break;
      this.next();
      const right = tok.text === '^' ? this.expr(power - 1) : this.expr(power);
      left = { t: 'binary', pos: tok.pos, op: tok.text, left, right };
    }
    return left;
  }

  private prefix(): Node {
    const tok = this.next();
    if (tok.kind === 'num') return { t: 'num', pos: tok.pos, value: tok.value!, unit: tok.unit ?? null };
    if (tok.kind === 'name') {
      if (this.tok.kind === 'op' && this.tok.text === '(') return this.call(tok);
      return { t: 'name', pos: tok.pos, name: tok.text };
    }
    if (tok.kind === 'op') {
      if (tok.text === '-' || tok.text === '+' || tok.text === 'not') {
        return { t: 'unary', pos: tok.pos, op: tok.text, arg: this.expr(PREFIX_POWER) };
      }
      if (tok.text === '(') {
        const node = this.expr(0);
        this.expect(')');
        return node;
      }
    }
    throw new ExprError(`unexpected ${describe(tok)}`, tok.pos);
  }

  private call(name: Token): Node {
    this.expect('(');
    const args: Node[] = [];
    if (this.tok.text !== ')') {
      args.push(this.expr(0));
      while (this.tok.kind === 'op' && this.tok.text === ',') {
        this.next();
        args.push(this.expr(0));
      }
    }
    this.expect(')');
    const spec = FUNCTIONS[name.text];
    if (!spec) throw new ExprError(`unknown function \`${name.text}\`${suggest(name.text, Object.keys(FUNCTIONS))}`, name.pos);
    const [lo, hi] = spec;
    if (args.length < lo || (hi !== null && args.length > hi)) {
      const want = lo === hi ? String(lo) : hi === null ? `${lo}+` : `${lo}-${hi}`;
      throw new ExprError(`\`${name.text}\` takes ${want} argument(s), got ${args.length}`, name.pos);
    }
    return { t: 'call', pos: name.pos, name: name.text, args };
  }
}

function* walk(node: Node): Generator<Node> {
  yield node;
  switch (node.t) {
    case 'call':
      for (const a of node.args) yield* walk(a);
      break;
    case 'unary':
      yield* walk(node.arg);
      break;
    case 'binary':
      yield* walk(node.left);
      yield* walk(node.right);
      break;
    case 'ternary':
      yield* walk(node.cond);
      yield* walk(node.then);
      yield* walk(node.other);
      break;
  }
}

const BINARY: Record<string, (a: number, b: number) => number> = {
  '+': (a, b) => a + b, '-': (a, b) => a - b, '*': (a, b) => a * b, '/': (a, b) => a / b,
  '^': (a, b) => a ** b, '<': (a, b) => +(a < b), '<=': (a, b) => +(a <= b),
  '>': (a, b) => +(a > b), '>=': (a, b) => +(a >= b), '==': (a, b) => +(a === b),
  '!=': (a, b) => +(a !== b), and: (a, b) => +(a !== 0 && b !== 0), or: (a, b) => +(a !== 0 || b !== 0),
  xor: (a, b) => +((a !== 0) !== (b !== 0)),
};

export type Env = Record<string, number>;

export class Expr {
  readonly names: Set<string>;

  constructor(readonly src: string, readonly root: Node) {
    this.names = new Set([...walk(root)].flatMap((n) => (n.t === 'name' ? [n.name] : [])));
  }

  /** Unit of a bare literal (`5ms` -> `s`). */
  get unit(): string | null {
    let node = this.root;
    while (node.t === 'unary' && (node.op === '-' || node.op === '+')) node = node.arg;
    return node.t === 'num' ? node.unit : null;
  }

  check(allowed: Iterable<string>): void {
    const known = new Set(allowed);
    for (const node of walk(this.root)) {
      if (node.t === 'name' && !known.has(node.name) && !(node.name in CONSTANTS)) {
        const options = [...known].sort();
        const hint = suggest(node.name, [...options, ...Object.keys(CONSTANTS)]);
        const listing = options.length && !hint ? ` (known: ${options.join(', ')})` : '';
        throw new ExprError(`unknown name \`${node.name}\`${hint}${listing}`, node.pos);
      }
    }
  }

  /** A fast closure for repeated evaluation (plots call it per sample). */
  compile(): (env: Env) => number {
    return compileNode(this.root);
  }

  evaluate(env: Env = {}): number {
    return this.compile()(env);
  }
}

function compileNode(node: Node): (env: Env) => number {
  switch (node.t) {
    case 'num': {
      const v = node.value;
      return () => v;
    }
    case 'name': {
      const { name, pos } = node;
      const constant = CONSTANTS[name];
      return (env) => {
        const v = env[name];
        if (v !== undefined) return v;
        if (constant !== undefined) return constant;
        throw new ExprError(`unknown name \`${name}\``, pos);
      };
    }
    case 'unary': {
      const arg = compileNode(node.arg);
      if (node.op === '-') return (env) => -arg(env);
      if (node.op === 'not') return (env) => +(arg(env) === 0);
      return arg;
    }
    case 'binary': {
      const [a, b, op] = [compileNode(node.left), compileNode(node.right), BINARY[node.op]];
      return (env) => op(a(env), b(env));
    }
    case 'ternary': {
      const [c, a, b] = [compileNode(node.cond), compileNode(node.then), compileNode(node.other)];
      return (env) => (c(env) !== 0 ? a(env) : b(env));
    }
    case 'call': {
      const fn = FUNCTIONS[node.name][2];
      const args = node.args.map(compileNode);
      return (env) => fn(...args.map((a) => a(env)));
    }
  }
}

export function parse(src: string | number): Expr {
  const text = typeof src === 'number' ? String(src) : src;
  return new Expr(text, new Parser(text).parse());
}
