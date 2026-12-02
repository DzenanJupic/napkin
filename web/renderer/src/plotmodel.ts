// A plot's numbers, independent of the drawing library: param values,
// curves, points and lines in display units, and the y range that keeps the
// curves in view. Expressions follow the sliders.

import { type Env, parse } from './expr';
import type { PlotData, PlotParam } from './types';

type Fn = (env: Env) => number;

export class PlotModel {
  readonly sliders: PlotParam[];
  values: Record<string, number> = {};
  env: Env = {};
  private constants: Map<string, Fn>;
  private curves: Map<string, { fn: Fn; domain?: [Fn, Fn]; at?: Fn }>;
  private pointFns: Map<string, [Fn, Fn]>;
  private lineFns: Map<string, Fn[]>;

  constructor(readonly data: PlotData) {
    this.sliders = data.params.filter((p) => p.expr === undefined);
    for (const p of this.sliders) this.values[p.name] = p.value!;
    this.constants = new Map(
      data.params.filter((p) => p.expr !== undefined).map((p) => [p.name, parse(p.expr!).compile()]),
    );
    this.curves = new Map(
      data.f.map((c) => [c.id, {
        fn: parse(c.expr).compile(),
        domain: c.domain ? [parse(c.domain[0]).compile(), parse(c.domain[1]).compile()] : undefined,
        at: c.at ? parse(c.at).compile() : undefined,
      }]),
    );
    this.pointFns = new Map(data.points.map((p) => [p.id, [parse(p.x).compile(), parse(p.y).compile()]]));
    this.lineFns = new Map((data.lines ?? []).map((l) => [l.id, l.coords.map((c) => parse(c).compile())]));
    this.refresh();
  }

  /** Recompute every param in definition order (constants may use sliders). */
  refresh(): void {
    const env: Env = {};
    for (const p of this.data.params) {
      env[p.name] = p.expr === undefined ? this.values[p.name] : this.constants.get(p.name)!(env);
    }
    this.env = env;
  }

  set(name: string, value: number): void {
    this.values[name] = value;
    this.refresh();
  }

  /** y of a curve in display units at x in display units (NaN outside its domain). */
  y(curve: string, xDisplay: number): number {
    const { x, y } = this.data;
    const c = this.curves.get(curve)!;
    const xs = xDisplay * x.scale;
    if (c.domain && (xs < c.domain[0](this.env) || xs > c.domain[1](this.env))) return NaN;
    return c.fn({ ...this.env, [x.var]: xs }) / y.scale;
  }

  /** The curve's domain in display units, or the plot's x range. */
  domain(curve: string): [number, number] {
    const { x } = this.data;
    const d = this.curves.get(curve)!.domain;
    return d ? [d[0](this.env) / x.scale, d[1](this.env) / x.scale] : [x.min / x.scale, x.max / x.scale];
  }

  /** Where a curve's inline label sits, in display units, if it has one. */
  labelAt(curve: string): [number, number] | null {
    const at = this.curves.get(curve)!.at;
    if (!at) return null;
    const xd = at(this.env) / this.data.x.scale;
    return [xd, this.y(curve, xd)];
  }

  /** A point's position in display units. */
  point(id: string): [number, number] {
    const [fx, fy] = this.pointFns.get(id)!;
    return [fx(this.env) / this.data.x.scale, fy(this.env) / this.data.y.scale];
  }

  /** A line's coordinates in display units, in the order of its `coords`. */
  line(id: string): number[] {
    const line = this.data.lines.find((l) => l.id === id)!;
    const fns = this.lineFns.get(id)!;
    const { x, y } = this.data;
    const scales = line.kind === 'x' ? [x.scale] : line.kind === 'y' ? [y.scale] : [x.scale, y.scale, x.scale, y.scale];
    return fns.map((fn, i) => fn(this.env) / scales[i]);
  }

  /** Smallest y range (display units) containing every curve, sampled. */
  extent(samples = 200): [number, number] | null {
    const { x } = this.data;
    let lo = Infinity;
    let hi = -Infinity;
    for (const id of this.curves.keys()) {
      for (let i = 0; i <= samples; i++) {
        const xd = (x.min + ((x.max - x.min) * i) / samples) / x.scale;
        const v = this.y(id, xd);
        if (Number.isFinite(v)) {
          lo = Math.min(lo, v);
          hi = Math.max(hi, v);
        }
      }
    }
    return Number.isFinite(lo) ? [lo, hi] : null;
  }
}
