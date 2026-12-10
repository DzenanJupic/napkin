// A plot's numbers, independent of the drawing library: param values,
// curves, sequences, points, lines, arcs and impulses in display units, and
// the y range that keeps them in view. Expressions follow the sliders.
//
// Display units: SI value / scale on a linear axis, decades above the axis
// minimum (log10(v / min)) on a log axis, so a log axis starts at 0 and the
// other axis, which sticks to 0, sits at its edge. Element ids are unique
// across the plot's panels.

import { type Env, parse } from './expr';
import type { PlotAxis, PlotData, PlotParam } from './types';

type Fn = (env: Env) => number;

const compile = (src: string): Fn => parse(src).compile();

export function toDisplay(axis: PlotAxis, v: number): number {
  return axis.log ? Math.log10(v / axis.min) : v / axis.scale;
}

export function fromDisplay(axis: PlotAxis, d: number): number {
  return axis.log ? axis.min * 10 ** d : d * axis.scale;
}

/** The signed angle from direction a to direction b the short way, in (-pi, pi]. */
export function sweep(a: number, b: number): number {
  return Math.atan2(Math.sin(b - a), Math.cos(b - a));
}

/** A bounding box [left, top, right, bottom] grown on one axis, centred, so
 * that one user unit is as many pixels across as up in a w × h board. */
export function equalUnits(
  box: [number, number, number, number], w: number, h: number,
): [number, number, number, number] {
  const [left, top, right, bottom] = box;
  const unit = Math.min(w / (right - left), h / (top - bottom)); // px per user unit
  const [dx, dy] = [(w / unit - (right - left)) / 2, (h / unit - (top - bottom)) / 2];
  return [left - dx, top + dy, right + dx, bottom - dy];
}

/** An arc in SI units: centre, radius, start angle and signed sweep. */
export interface ArcGeometry {
  cx: number;
  cy: number;
  r: number;
  start: number;
  sweep: number;
}

interface CurveFns {
  panel: number;
  fn: Fn;
  domain?: [Fn, Fn];
  at?: Fn;
  stem?: Fn;
  fill?: [Fn, Fn]; // a shaded span [a, b] under the curve
}

export class PlotModel {
  readonly sliders: PlotParam[];
  values: Record<string, number> = {};
  env: Env = {};
  private constants: Map<string, Fn>;
  private curves = new Map<string, CurveFns>();
  private pointFns = new Map<string, { panel: number; x: Fn; y: Fn }>();
  private lineFns = new Map<string, { panel: number; fns: Fn[] }>();
  private impulseFns = new Map<string, { panel: number; at: Fn; weight: Fn }>();
  private arcFns = new Map<string, { panel: number; fns: Fn[] }>(); // cx, cy, r, from, to
  private tickFns = new Map<string, Fn>(); // by expression

  constructor(readonly data: PlotData) {
    this.sliders = data.params.filter((p) => p.expr === undefined);
    for (const p of this.sliders) this.values[p.name] = p.value!;
    this.constants = new Map(
      data.params.filter((p) => p.expr !== undefined).map((p) => [p.name, compile(p.expr!)]),
    );
    data.panels.forEach((panel, i) => {
      for (const c of panel.f) {
        this.curves.set(c.id, {
          panel: i,
          fn: compile(c.expr),
          domain: c.domain ? [compile(c.domain[0]), compile(c.domain[1])] : undefined,
          at: c.at ? compile(c.at) : undefined,
          stem: c.stem ? compile(c.stem) : undefined,
          fill: Array.isArray(c.fill) ? [compile(c.fill[0]), compile(c.fill[1])] : undefined,
        });
      }
      for (const p of panel.points) this.pointFns.set(p.id, { panel: i, x: compile(p.x), y: compile(p.y) });
      for (const l of panel.lines) this.lineFns.set(l.id, { panel: i, fns: l.coords.map(compile) });
      for (const a of panel.arcs ?? []) {
        this.arcFns.set(a.id, { panel: i, fns: [...a.at, a.r, a.from, a.to].map(compile) });
      }
      for (const d of panel.impulses) {
        this.impulseFns.set(d.id, { panel: i, at: compile(d.at), weight: compile(d.weight) });
      }
    });
    for (const axis of [data.x, ...data.panels.map((p) => p.y)]) {
      for (const [, , src] of axis.ticks ?? []) if (src !== undefined) this.tickFns.set(src, compile(src));
    }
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

  private yAxis(panel: number): PlotAxis {
    return this.data.panels[panel].y;
  }

  /** The SI value of a curve at an SI x, NaN outside its domain. */
  private value(c: CurveFns, xs: number): number {
    if (c.domain && (xs < c.domain[0](this.env) || xs > c.domain[1](this.env))) return NaN;
    return c.fn({ ...this.env, [this.data.x.var]: xs });
  }

  /** y of a curve in display units at x in display units (NaN outside its domain). */
  y(curve: string, xDisplay: number): number {
    const c = this.curves.get(curve)!;
    return toDisplay(this.yAxis(c.panel), this.value(c, fromDisplay(this.data.x, xDisplay)));
  }

  /** The curve's domain in display units, or the plot's x range. */
  domain(curve: string): [number, number] {
    const { x } = this.data;
    const d = this.curves.get(curve)!.domain;
    const [lo, hi] = d ? [d[0](this.env), d[1](this.env)] : [x.min, x.max];
    return [toDisplay(x, lo), toDisplay(x, hi)];
  }

  /** The span [a, b] a curve's `fill` shades, in display units; null if none is given. */
  fillSpan(curve: string): [number, number] | null {
    const f = this.curves.get(curve)!.fill;
    return f ? [toDisplay(this.data.x, f[0](this.env)), toDisplay(this.data.x, f[1](this.env))] : null;
  }

  /** A sequence's sample positions (display units): multiples of its spacing in view. */
  stems(curve: string): number[] {
    const c = this.curves.get(curve)!;
    if (!c.stem) return [];
    const { x } = this.data;
    const step = c.stem(this.env);
    const [lo, hi] = c.domain ? [c.domain[0](this.env), c.domain[1](this.env)] : [x.min, x.max];
    const out: number[] = [];
    for (let k = Math.ceil(lo / step - 1e-9); k <= Math.floor(hi / step + 1e-9); k++) {
      out.push(toDisplay(x, k * step));
    }
    return out;
  }

  /** Where a curve's inline label sits, in display units, if it has one. */
  labelAt(curve: string): [number, number] | null {
    const at = this.curves.get(curve)!.at;
    if (!at) return null;
    const xd = toDisplay(this.data.x, at(this.env));
    return [xd, this.y(curve, xd)];
  }

  /** A point's position in display units. */
  point(id: string): [number, number] {
    const p = this.pointFns.get(id)!;
    return [toDisplay(this.data.x, p.x(this.env)), toDisplay(this.yAxis(p.panel), p.y(this.env))];
  }

  /** A line's coordinates in display units, in the order of its `coords`. */
  line(id: string): number[] {
    const { panel, fns } = this.lineFns.get(id)!;
    const line = this.data.panels[panel].lines.find((l) => l.id === id)!;
    const [x, y] = [this.data.x, this.yAxis(panel)];
    const axes = line.kind === 'x' ? [x] : line.kind === 'y' ? [y] : [x, y, x, y];
    return fns.map((fn, i) => toDisplay(axes[i], fn(this.env)));
  }

  /** An axis' explicit tick positions in display units; a tick at an
   * expression over the params (`tau`) follows the sliders. */
  ticks(axis: PlotAxis): number[] {
    return (axis.ticks ?? []).map(([at, , src]) =>
      toDisplay(axis, src === undefined ? at * axis.scale : this.tickFns.get(src)!(this.env)));
  }

  /** An arc's geometry in SI units. */
  arc(id: string): ArcGeometry {
    const [cx, cy, r, from, to] = this.arcFns.get(id)!.fns.map((fn) => fn(this.env));
    return { cx, cy, r, start: from, sweep: sweep(from, to) };
  }

  /** A point on an arc in display units: t = 0 at its start, 1 at its end,
   * radius × `scale` (labels sit just outside). */
  arcPoint(id: string, t: number, scale = 1): [number, number] {
    const { cx, cy, r, start, sweep: s } = this.arc(id);
    const a = start + s * t;
    return [
      toDisplay(this.data.x, cx + scale * r * Math.cos(a)),
      toDisplay(this.yAxis(this.arcFns.get(id)!.panel), cy + scale * r * Math.sin(a)),
    ];
  }

  /** An impulse's position and weight (arrow tip) in display units. */
  impulse(id: string): [number, number] {
    const d = this.impulseFns.get(id)!;
    return [toDisplay(this.data.x, d.at(this.env)), toDisplay(this.yAxis(d.panel), d.weight(this.env))];
  }

  /** The box [xmin, xmax, ymin, ymax] (display units) holding a panel's
   * segments, points and arcs, or null if it has none. */
  shapes(panel = 0): [number, number, number, number] | null {
    const p = this.data.panels[panel];
    const xs: number[] = [];
    const ys: number[] = [];
    for (const l of p.lines) {
      if (l.kind !== 'segment') continue;
      const [x1, y1, x2, y2] = this.line(l.id);
      xs.push(x1, x2);
      ys.push(y1, y2);
    }
    for (const pt of p.points) {
      const [x, y] = this.point(pt.id);
      xs.push(x);
      ys.push(y);
    }
    for (const a of p.arcs ?? []) {
      for (const t of [0, 0.25, 0.5, 0.75, 1]) {
        const [x, y] = this.arcPoint(a.id, t);
        xs.push(x);
        ys.push(y);
      }
    }
    const fx = xs.filter(Number.isFinite);
    const fy = ys.filter(Number.isFinite);
    if (!fx.length || !fy.length) return null;
    return [Math.min(...fx), Math.max(...fx), Math.min(...fy), Math.max(...fy)];
  }

  /** Smallest y range (display units) holding a panel's curves, sequences and
   * impulses, sampled; sequences and impulses start at 0. */
  extent(panel = 0, samples = 200): [number, number] | null {
    const { x } = this.data;
    const p = this.data.panels[panel];
    const values: number[] = [];
    const [x0, x1] = [toDisplay(x, x.min), toDisplay(x, x.max)];
    for (const c of p.f) {
      if (c.stem) {
        for (const xd of this.stems(c.id)) values.push(this.y(c.id, xd));
        values.push(0);
      } else {
        for (let i = 0; i <= samples; i++) values.push(this.y(c.id, x0 + ((x1 - x0) * i) / samples));
      }
    }
    for (const d of p.impulses) values.push(this.impulse(d.id)[1], 0);
    for (const b of p.bars ?? []) for (const [, , h] of b.rects) values.push(toDisplay(p.y, h), 0);
    const finite = values.filter(Number.isFinite);
    return finite.length ? [Math.min(...finite), Math.max(...finite)] : null;
  }
}
