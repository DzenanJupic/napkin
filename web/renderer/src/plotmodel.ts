// A plot's numbers, independent of the drawing library: param values,
// curves in display units, and the y range that keeps them in view.

import { type Env, parse } from './expr';
import type { PlotData, PlotParam } from './types';

type Fn = (env: Env) => number;

export class PlotModel {
  readonly sliders: PlotParam[];
  values: Record<string, number> = {};
  env: Env = {};
  private constants: Map<string, Fn>;
  private curves: Map<string, Fn>;
  private pointFns: Map<string, [Fn, Fn]>;

  constructor(readonly data: PlotData) {
    this.sliders = data.params.filter((p) => p.expr === undefined);
    for (const p of this.sliders) this.values[p.name] = p.value!;
    this.constants = new Map(
      data.params.filter((p) => p.expr !== undefined).map((p) => [p.name, parse(p.expr!).compile()]),
    );
    this.curves = new Map(data.f.map((c) => [c.id, parse(c.expr).compile()]));
    this.pointFns = new Map(
      data.points.map((p) => [p.id, [parse(p.x).compile(), parse(p.y).compile()]]),
    );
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

  /** y of a curve in display units at x in display units. */
  y(curve: string, xDisplay: number): number {
    const { x, y } = this.data;
    const env = { ...this.env, [x.var]: xDisplay * x.scale };
    return this.curves.get(curve)!(env) / y.scale;
  }

  /** A point's position in display units. */
  point(id: string): [number, number] {
    const [fx, fy] = this.pointFns.get(id)!;
    return [fx(this.env) / this.data.x.scale, fy(this.env) / this.data.y.scale];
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
