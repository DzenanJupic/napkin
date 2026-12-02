import { describe, expect, it } from 'vitest';
import cases from '../../../conformance/expr.json';
import { ExprError, parse } from '../src/expr';
import { formatSI } from '../src/units';

interface ValueCase { expr: string; value: number; vars?: Record<string, number>; unit?: string | null }
interface ErrorCase { expr: string; error: string; vars?: Record<string, number> }

const close = (a: number, b: number) => Math.abs(a - b) <= Math.max(1e-12 * Math.abs(b), 1e-15);

describe('conformance/expr.json', () => {
  for (const c of cases.values as ValueCase[]) {
    it(`evaluates ${c.expr}`, () => {
      const e = parse(c.expr);
      e.check(Object.keys(c.vars ?? {}));
      const got = e.evaluate(c.vars ?? {});
      expect(close(got, c.value), `${got} != ${c.value}`).toBe(true);
      if ('unit' in c) expect(e.unit).toBe(c.unit);
    });
  }
  for (const c of cases.errors as ErrorCase[]) {
    it(`rejects ${c.expr || '<empty>'}`, () => {
      let message = '';
      try {
        parse(c.expr).check(Object.keys(c.vars ?? {}));
      } catch (e) {
        expect(e).toBeInstanceOf(ExprError);
        message = (e as Error).message;
      }
      expect(message).toContain(c.error);
    });
  }
});

describe('formatSI matches the server', () => {
  it.each([
    [0.0015, 's', '1.5ms'], [4700, 'Ω', '4.7kΩ'], [1e-7, 'F', '100nF'], [0, 'V', '0V'],
    [999.99, null, '1k'], [2.2e-6, 'F', '2.2µF'], [-0.0025, 'A', '-2.5mA'],
  ])('%s %s -> %s', (value, unit, text) => {
    expect(formatSI(value as number, unit as string | null)).toBe(text);
  });
});
