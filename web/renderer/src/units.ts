// SI-suffixed literals and their formatting. Mirrors server/src/napkin/units.py;
// both are pinned by conformance/expr.json.

export const PREFIXES: Record<string, number> = {
  f: 1e-15, p: 1e-12, n: 1e-9, u: 1e-6, 'µ': 1e-6, m: 1e-3, k: 1e3, M: 1e6,
  meg: 1e6, Meg: 1e6, MEG: 1e6, G: 1e9, T: 1e12,
};

export const UNITS = new Set(['s', 'Hz', 'V', 'A', 'Ω', 'Ohm', 'F', 'H', 'W', 'S', 'C', 'J',
  'K', 'eV']);

const PREFIX_ORDER = Object.keys(PREFIXES).sort((a, b) => b.length - a.length);

export const NUMBER_RE = /(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?/y;
export const SUFFIX_RE = /[A-Za-zµΩ]+/y;

export class SuffixError extends Error {}

const canonicalUnit = (unit: string) => (unit === 'Ohm' ? 'Ω' : unit);

/** `ms` -> [1e-3, "s"], `k` -> [1e3, null], `F` -> [1, "F"]. */
export function splitSuffix(suffix: string): [number, string | null] {
  if (UNITS.has(suffix)) return [1, canonicalUnit(suffix)];
  for (const prefix of PREFIX_ORDER) {
    if (suffix.startsWith(prefix)) {
      const rest = suffix.slice(prefix.length);
      if (rest === '') return [PREFIXES[prefix], null];
      if (UNITS.has(rest)) return [PREFIXES[prefix], canonicalUnit(rest)];
    }
  }
  const units = [...UNITS].filter((u) => u !== 'Ohm').sort().join(' ');
  throw new SuffixError(
    `unknown suffix \`${suffix}\`: use an SI prefix (f p n u m k M G T) and/or a unit (${units}); write \`*\` to multiply`,
  );
}

const DISPLAY: [number, string][] = [
  [1e12, 'T'], [1e9, 'G'], [1e6, 'M'], [1e3, 'k'], [1, ''], [1e-3, 'm'],
  [1e-6, 'µ'], [1e-9, 'n'], [1e-12, 'p'], [1e-15, 'f'],
];

/** Scale and prefix that put `magnitude` into [1, 1000). */
export function choosePrefix(magnitude: number): [number, string] {
  if (!Number.isFinite(magnitude) || magnitude === 0) return [1, ''];
  for (const [scale, prefix] of DISPLAY) {
    if (magnitude >= scale * 0.9995) return [scale, prefix];
  }
  return DISPLAY[DISPLAY.length - 1];
}

/** Python's `f"{x:.3g}"`: significant digits without trailing zeros. */
export function formatG(value: number, digits = 3): string {
  if (value === 0) return '0';
  const exp = Math.floor(Math.log10(Math.abs(value)));
  if (exp < -4 || exp >= digits) {
    return value.toExponential(digits - 1).replace(/\.?0+e/, 'e').replace(/e\+?(-?)(\d)$/, 'e$10$2');
  }
  return String(Number(value.toPrecision(digits)));
}

/** `0.0015, "s"` -> `1.5ms` (`1,5ms` with a decimal comma). Without a unit, a
 * value below 1 stays a plain number (`0.8`, `1e-05`): `800m` reads as metres. */
export function formatSI(value: number, unit: string | null = null, digits = 3, decimal: 'point' | 'comma' = 'point'): string {
  if (!Number.isFinite(value)) return String(value);
  const [scale, prefix] = !unit && Math.abs(value) < 1 ? [1, ''] : choosePrefix(Math.abs(value));
  let text = formatG(value / scale, digits);
  let shown = prefix;
  if (text.includes('e')) {
    text = formatG(value, digits);
    shown = '';
  }
  if (decimal === 'comma') text = text.replace('.', ',');
  return `${text}${shown}${unit ?? ''}`;
}
