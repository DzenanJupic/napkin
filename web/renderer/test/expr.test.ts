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

describe('conformance/expr.json formats', () => {
  for (const c of cases.formats as { value: number; unit: string | null; text: string }[]) {
    it(`shows ${c.value} ${c.unit ?? ''} as ${c.text}`, () => {
      expect(formatSI(c.value, c.unit)).toBe(c.text);
    });
  }
});
