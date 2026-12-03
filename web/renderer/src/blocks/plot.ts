// plot: JSXGraph draws each panel; params with a range become sliders shared
// by all panels. The server sends the layout (ranges, scales, labels, ticks);
// see PlotData. A log axis is drawn in log10 coordinates with the server's
// decade ticks.

import JXG from 'jsxgraph';
import { equalUnits, fromDisplay, PlotModel, toDisplay } from '../plotmodel';
import { renderTex } from '../tex';
import type {
  BlockContext, BlockItem, BlockRenderer, PlotArc, PlotAxis, PlotData, PlotLine, PlotPanel, PlotTick,
} from '../types';
import { formatSI } from '../units';

const PARAM_INTERVAL = 120; // ms between slider reports while dragging
const ASPECT = [1, 2.4]; // board width / height an equal-aspect plot may take
const MIN_SWEEP = (0.5 * Math.PI) / 180; // an arc this small is not drawn
const GROW_PAD = 0.1; // of the shapes' span, added when an equal-aspect view grows
const LABEL_OUT = 1.35; // an arc's label sits at this many radii
const LABEL_GAP = 4; // px between a segment and its label

const CURVE_STYLES = {
  solid: { strokeWidth: 2.5, dash: 0 },
  dashed: { strokeWidth: 2.5, dash: 2 },
  // JSXGraph's dots: zero-length dashes with round caps, spaced by the stroke width
  dotted: { strokeWidth: 2.5, dash: 7, lineCap: 'round', dashScale: true },
  thin: { strokeWidth: 1.2, dash: 0 },
  bold: { strokeWidth: 4, dash: 0 },
} as const;

let boards = 0;

export class PlotBlock implements BlockRenderer {
  readonly element: HTMLElement;
  private boards: JXG.Board[] = [];
  private model: PlotModel | null = null;
  private elements = new Map<string, JXG.GeometryElement[]>();
  private widths = new Map<string, number>(); // unselected stroke width per id
  private tickUpdates: (() => void)[] = []; // move ticks that follow a slider
  private selected = new Set<string>();
  private lastSent = 0;
  private pending: number | undefined;

  constructor(private ctx: BlockContext) {
    this.element = document.createElement('div');
    this.element.className = 'nk-figure nk-plot';
  }

  render(item: BlockItem): string | null {
    const data = item.data as unknown as PlotData;
    this.teardown();
    try {
      this.model = new PlotModel(data);
    } catch (e) {
      return (e as Error).message;
    }
    this.element.innerHTML = '';
    const stacked = data.panels.length > 1;
    const hosts = data.panels.map((panel, i) => {
      const frame = div(`nk-plot-frame${stacked ? ' nk-plot-stacked' : ''}`);
      const ylabel = div('nk-axis-label nk-ylabel', panel.y.label ? renderTex(panel.y.label) : '');
      const host = div('nk-board');
      host.id = `nk-board-${++boards}`;
      if (panel.y.size && panel.y.size !== 1) { // as the CSS has it, a plain panel is 16 : 10
        host.style.aspectRatio = `16 / ${(stacked ? 6.5 : 10) * panel.y.size}`;
      }
      if (data.aspect === 'equal') {
        host.classList.add('nk-equal');
        const ratio = span(data.x) / span(panel.y);
        host.style.aspectRatio = String(Math.min(Math.max(ratio, ASPECT[0]), ASPECT[1]));
      }
      frame.append(ylabel, host);
      if (i === data.panels.length - 1) frame.append(div('nk-axis-label nk-xlabel', renderTex(data.x.label)));
      this.element.append(frame);
      return host;
    });
    if (data.legend) this.element.append(this.legend(data));
    if (this.model.sliders.length) this.element.append(this.sliders(data));
    // JSXGraph needs laid-out elements; wait for the frames to be attached.
    requestAnimationFrame(() => {
      data.panels.forEach((panel, i) => this.draw(hosts[i], data, panel, i === data.panels.length - 1));
      this.setSelected(this.selected);
    });
    return null;
  }

  private draw(host: HTMLElement, data: PlotData, panel: PlotPanel, last: boolean): void {
    if (!host.isConnected || !this.model) return;
    const model = this.model;
    const { x } = data;
    const { y } = panel;
    const [x0, x1] = [toDisplay(x, x.min), toDisplay(x, x.max)];
    const [y0, y1] = [toDisplay(y, y.min), toDisplay(y, y.max)];
    // Room left of and below the data for the axes' tick labels, in pixels.
    const room = { x: last ? 24 : 6, y: 38 };
    const [w, h] = [host.clientWidth || 600, host.clientHeight || 375];
    const [padL, padR] = edgePads(x1 - x0, w, room.y, 0.02);
    const [padB, padT] = edgePads(y1 - y0, h, room.x, 0.03);
    let box: [number, number, number, number] = [x0 - padL, y1 + padT, x1 + padR, y0 - padB];
    if (data.aspect === 'equal') box = equalUnits(box, w, h);
    // A box (grid) keeps the axes at the data's lower and left edges, like the
    // static figure; middle axes stay at 0 and stick to the edge when 0 leaves the view.
    const comma = this.ctx.theme.decimal === 'comma';
    const grid = (data.axes ?? 'box') === 'box' || Boolean(x.log || y.log);
    const axisFor = (axis: PlotAxis, labels: boolean, side: 'x' | 'y') => {
      const ticks = axis.ticks ?? (axis.log ? [] : null);
      return {
        ...(grid
          // As seen along the axis: the x axis' right side is below it.
          // anchorDist in user units: JSXGraph converts pixels with the wrong axis' unit.
          ? { position: 'fixed', anchor: side === 'x' ? 'right' : 'left', anchorDist: side === 'x' ? padB : padL }
          : { position: 'sticky', anchor: 'left right', anchorDist: 0 }),
        lastArrow: !grid,
        ticks: {
          label: { fontSize: 12 },
          // At the box's edge, 0 is a tick like any other; through 0 it is the origin.
          ...(grid ? { drawZero: true } : { majorHeight: 10, minorHeight: 4, insertTicks: true }),
          // Explicit ticks replace the automatic ones (drawn below).
          ...(ticks || !labels ? { drawLabels: false } : {}),
          ...(ticks ? { majorHeight: 0, minorTicks: 0 } : {}),
          ...(comma ? { generateLabelText: commaLabels } : {}),
        },
      };
    };
    const board = JXG.JSXGraph.initBoard(host.id, {
      boundingbox: box,
      axis: true,
      defaultAxes: { x: axisFor(x, last, 'x'), y: axisFor(y, true, 'y') },
      keepAspectRatio: false,
      showCopyright: false,
      showNavigation: false,
      pan: { enabled: true, needTwoFingers: true },
      zoom: { wheel: true, needShift: true },
    } as Partial<JXG.BoardAttributes>);
    this.boards.push(board);
    this.ticks(board, 'x', x, last, grid ? padB : null);
    this.ticks(board, 'y', y, true, grid ? padL : null);
    for (const line of panel.lines) this.line(board, line);
    for (const arc of panel.arcs ?? []) this.arc(board, arc);
    for (const curve of panel.f) {
      const style = CURVE_STYLES[curve.style ?? 'solid'];
      const attrs = { strokeColor: curve.color, highlightStrokeColor: curve.color, name: '' };
      if (curve.stem) {
        this.stems(board, curve.id, attrs);
        continue;
      }
      // RDP smoothing (on by default) measures in user units and drops visible
      // detail on anisotropic axes such as 2 decades × 200°.
      const graph = board.create('functiongraph', [
        (xd: number) => model.y(curve.id, xd),
        () => model.domain(curve.id)[0],
        () => model.domain(curve.id)[1],
      ], { ...attrs, ...style, highlightStrokeWidth: style.strokeWidth + 1, RDPsmoothing: false }) as JXG.Curve;
      graph.on('down', (e: Event) => {
        const [ux] = board.getUsrCoordsOfMouse(e);
        this.ctx.select([curve.id], false);
        this.ctx.probe(curve.id, fromDisplay(x, ux));
      });
      this.mark(curve.id, graph, style.strokeWidth);
      if (curve.at) {
        board.create('text', [() => model.labelAt(curve.id)![0], () => model.labelAt(curve.id)![1], renderTex(curve.label)], {
          display: 'html', anchorX: 'left', anchorY: 'bottom', fixed: true, highlight: false,
          cssStyle: `color:${curve.color}`,
        });
      }
    }
    for (const imp of panel.impulses) {
      const at = () => model.impulse(imp.id);
      const arrow = board.create('arrow', [[() => at()[0], 0], [() => at()[0], () => at()[1]]], {
        strokeColor: '#111', strokeWidth: 2, fixed: true, highlight: false,
      });
      arrow.on('down', () => this.ctx.select([imp.id], false));
      this.mark(imp.id, arrow, 2);
      board.create('text', [() => at()[0], () => at()[1], renderTex(imp.label)], {
        display: 'html', fixed: true, highlight: false, anchorX: 'left',
        anchorY: 'bottom', offset: [4, 0],
      });
    }
    for (const point of panel.points) {
      const p = board.create('point', [() => model.point(point.id)[0], () => model.point(point.id)[1]], {
        fixed: true,
        size: 3,
        strokeColor: '#111',
        fillColor: '#111',
        name: point.label ? renderTex(point.label) : '',
        withLabel: Boolean(point.label),
        label: { display: 'html', offset: [-6, 12], anchorX: 'right' },
        showInfobox: false,
      }) as JXG.Point;
      p.on('down', () => this.ctx.select([point.id], false));
      this.mark(point.id, p, 3);
    }
  }

  /** A sequence: a stem and a dot per sample, all one element. */
  private stems(board: JXG.Board, id: string, attrs: Record<string, unknown>): void {
    const model = this.model!;
    const xAxis = model.data.x;
    for (const xd of model.stems(id)) {
      const top = () => model.y(id, xd);
      const stem = board.create('segment', [[xd, 0], [xd, top]], {
        ...attrs, strokeWidth: 2, fixed: true, highlight: false,
      }) as JXG.GeometryElement;
      const dot = board.create('point', [xd, top], {
        ...attrs, fillColor: attrs.strokeColor, size: 3, fixed: true, withLabel: false, showInfobox: false, highlight: false,
      }) as JXG.GeometryElement;
      for (const el of [stem, dot]) {
        el.on('down', () => {
          this.ctx.select([id], false);
          this.ctx.probe(id, fromDisplay(xAxis, xd));
        });
        this.mark(id, el, el === dot ? 3 : 2);
      }
    }
  }

  /** Ticks at given positions with TeX labels (pi/2, tau, 10^3). Tick labels
   * are SVG text in JSXGraph, which cannot hold KaTeX, so the labels are HTML
   * texts that follow the axis. A log axis gets minor ticks too. `edge` is
   * the box axis' distance from the board's edge (user units); null for middle axes. */
  private ticks(board: JXG.Board, axis: 'x' | 'y', spec: PlotAxis, labels: boolean, edge: number | null): void {
    const ticks: PlotTick[] | null = spec.ticks;
    if (!ticks) return;
    const grid = edge !== null;
    const axisElement = board.defaultAxes[axis] as unknown as JXG.Line;
    // JSXGraph keeps this array and reads it on every update.
    const at = this.model!.ticks(spec);
    if (ticks.some((tick) => tick.length > 2)) {
      this.tickUpdates.push(() => at.splice(0, at.length, ...this.model!.ticks(spec)));
    }
    const height = grid ? -1 : 8;
    board.create('ticks', [axisElement, at], {
      drawLabels: false, drawZero: true, majorHeight: height, strokeOpacity: grid ? 0.15 : 1,
    });
    if (spec.log) {
      const minor: number[] = [];
      for (let k = Math.floor(Math.log10(spec.min)); k <= Math.ceil(Math.log10(spec.max)); k++) {
        for (let m = 2; m < 10; m++) minor.push(toDisplay(spec, m * 10 ** k));
      }
      board.create('ticks', [axisElement, minor], { drawLabels: false, majorHeight: 4, strokeOpacity: 0.6 });
    }
    if (!labels) return;
    // Where the axis currently is: at the box's edge, or at 0 unless it sticks to an edge.
    const across = () => {
      const [left, top, right, bottom] = board.getBoundingBox();
      if (grid) return axis === 'x' ? bottom + edge : left + edge;
      return axis === 'x' ? Math.min(Math.max(0, bottom), top) : Math.min(Math.max(0, left), right);
    };
    ticks.forEach(([, label], i) => {
      const position: [() => number, () => number] = axis === 'x' ? [() => at[i], across] : [across, () => at[i]];
      board.create('text', [...position, renderTex(label)], {
        display: 'html', fixed: true, highlight: false,
        anchorX: axis === 'x' ? 'middle' : 'right', anchorY: axis === 'x' ? 'top' : 'middle',
        offset: axis === 'x' ? [0, -8] : [-8, 0], cssClass: 'nk-tick', highlightCssClass: 'nk-tick',
      });
    });
  }

  /** A helper line (dashed, grey), dimension arrow, plain line or arrow. */
  private line(board: JXG.Board, line: PlotLine): void {
    const model = this.model!;
    const c = (i: number) => () => model.line(line.id)[i];
    const width = line.style === 'arrow' ? 2.2 : 1.2;
    const attrs = {
      strokeColor: line.color,
      strokeWidth: width,
      dash: line.style === 'helper' ? 2 : 0,
      fixed: true,
      highlight: false,
      firstArrow: line.style === 'dim',
      lastArrow: line.style === 'arrow' ? { type: 2, size: 7 } : line.style === 'dim',
    };
    let el: JXG.GeometryElement;
    if (line.kind === 'segment') {
      el = board.create('segment', [[c(0), c(1)], [c(2), c(3)]], attrs);
    } else if (line.kind === 'x') {
      el = board.create('line', [[c(0), 0], [c(0), 1]], attrs);
    } else {
      el = board.create('line', [[0, c(0)], [1, c(0)]], attrs);
    }
    el.on('down', () => this.ctx.select([line.id], false));
    this.mark(line.id, el, width);
    if (!line.label) return;
    const label = { display: 'html', fixed: true, highlight: false, cssStyle: 'padding: 2px 4px' } as const;
    if (line.kind === 'segment' && line.side) {
      // Beside the segment (at `pos`, default the middle), on the given side
      // seen along it; the gap is in pixels, so it holds for unequal axis units.
      const normal = () => {
        const [dx, dy] = [(c(2)() - c(0)()) * board.unitX, (c(3)() - c(1)()) * board.unitY];
        const n = Math.hypot(dx, dy) || 1;
        const sign = line.side === 'left' ? 1 : -1;
        return [(-dy / n) * sign, (dx / n) * sign];
      };
      const [nx, ny] = normal();
      const at = (i: number) => () => {
        const n = normal();
        const unit = i === 0 ? board.unitX : board.unitY;
        return c(i)() + (line.pos ?? 0.5) * (c(i + 2)() - c(i)()) + (n[i] * LABEL_GAP) / unit;
      };
      board.create('text', [at(0), at(1), renderTex(line.label)], {
        ...label, strokeColor: line.color,
        anchorX: nx > 0.38 ? 'left' : nx < -0.38 ? 'right' : 'middle',
        anchorY: ny > 0.38 ? 'bottom' : ny < -0.38 ? 'top' : 'middle',
      });
    } else if (line.kind === 'segment') {
      const [x1, y1, x2, y2] = [c(0), c(1), c(2), c(3)];
      const vertical = Math.abs(x2() - x1()) < Math.abs(y2() - y1()) * 1e-9 + 1e-12;
      board.create('text', [() => (x1() + x2()) / 2, () => (y1() + y2()) / 2, renderTex(line.label)], {
        ...label, anchorX: vertical ? 'left' : 'middle', anchorY: vertical ? 'middle' : 'bottom',
      });
    } else {
      // Beside the line, at `pos` of the view from its bottom or left (default
      // halfway), as in the static figure. The box is [left, top, right, bottom].
      const along = (i: number) => () => {
        const b = board.getBoundingBox();
        return i === 1 ? b[3] + (line.pos ?? 0.5) * (b[1] - b[3]) : b[0] + (line.pos ?? 0.5) * (b[2] - b[0]);
      };
      const at: [() => number, () => number] = line.kind === 'x' ? [c(0), along(1)] : [along(0), c(0)];
      board.create('text', [...at, renderTex(line.label)], {
        ...label, anchorX: line.kind === 'x' ? 'left' : 'middle', anchorY: line.kind === 'x' ? 'middle' : 'bottom',
      });
    }
  }

  /** An angle mark: the short arc from `from` to `to`, arrowhead at `to`;
   * hidden while the two directions agree. */
  private arc(board: JXG.Board, arc: PlotArc): void {
    const model = this.model!;
    const visible = () => Math.abs(model.arc(arc.id).sweep) > MIN_SWEEP;
    const at = (t: number, scale: number, i: number) => visible() ? model.arcPoint(arc.id, t, scale)[i] : NaN;
    const curve = board.create('curve', [(t: number) => at(t, 1, 0), (t: number) => at(t, 1, 1), 0, 1], {
      strokeColor: '#111', strokeWidth: 1.2, fixed: true, highlight: false, lastArrow: { type: 2, size: 4 },
    }) as JXG.Curve;
    curve.on('down', () => this.ctx.select([arc.id], false));
    this.mark(arc.id, curve, 1.2);
    if (!arc.label) return;
    board.create('text', [() => at(0.5, LABEL_OUT, 0), () => at(0.5, LABEL_OUT, 1), renderTex(arc.label)], {
      display: 'html', fixed: true, highlight: false, anchorX: 'middle', anchorY: 'middle',
    });
  }

  private mark(id: string, el: JXG.GeometryElement, width: number): void {
    this.elements.set(id, [...(this.elements.get(id) ?? []), el]);
    this.widths.set(`${id}:${el.elType}`, width);
    (el as unknown as { rendNode?: Element }).rendNode?.setAttribute('data-napkin-id', id);
  }

  private legend(data: PlotData): HTMLElement {
    const legend = div('nk-legend');
    for (const curve of data.panels.flatMap((p) => p.f)) {
      const entry = document.createElement('button');
      entry.type = 'button';
      entry.className = 'nk-legend-entry';
      entry.dataset.napkinId = curve.id;
      entry.innerHTML = `<span class="nk-swatch" style="background:${curve.color}"></span>${renderTex(curve.label)}`;
      entry.addEventListener('click', (e) => this.ctx.select([curve.id], e.shiftKey));
      legend.append(entry);
    }
    return legend;
  }

  private sliders(data: PlotData): HTMLElement {
    const box = div('nk-params');
    for (const p of this.model!.sliders) {
      const row = document.createElement('label');
      row.className = 'nk-param';
      row.dataset.napkinId = p.name;
      const input = document.createElement('input');
      input.type = 'range';
      input.min = String(p.min);
      input.max = String(p.max);
      input.step = p.step ? String(p.step) : String((p.max! - p.min!) / 500);
      input.value = String(p.value);
      const decimal = this.ctx.theme.decimal;
      const value = div('nk-param-value', formatSI(p.value!, p.unit ?? null, 3, decimal));
      row.append(div('nk-param-label', renderTex(p.label ?? p.name)), input, value);
      input.addEventListener('input', () => {
        const v = Number(input.value);
        value.textContent = formatSI(v, p.unit ?? null, 3, decimal);
        this.model!.set(p.name, v);
        this.redraw(data);
        this.report(p.name, v, false);
      });
      input.addEventListener('change', () => this.report(p.name, Number(input.value), true));
      box.append(row);
    }
    return box;
  }

  private report(name: string, value: number, final: boolean): void {
    window.clearTimeout(this.pending);
    const now = Date.now();
    if (final || now - this.lastSent > PARAM_INTERVAL) {
      this.lastSent = now;
      this.ctx.param(name, value);
    } else {
      this.pending = window.setTimeout(() => this.report(name, value, true), PARAM_INTERVAL);
    }
  }

  /** Redraw after a slider move; grow (never shrink) an automatic y range,
   * and an equal-aspect view to keep its shapes in sight. */
  private redraw(data: PlotData): void {
    if (!this.model) return;
    for (const update of this.tickUpdates) update();
    this.boards.forEach((board, i) => {
      if (data.aspect === 'equal') {
        const shapes = this.model!.shapes(i);
        const [left, top, right, bottom] = board.getBoundingBox();
        if (shapes) {
          const [x0, x1, y0, y1] = shapes;
          if (x0 < left || x1 > right || y0 < bottom || y1 > top) {
            const pad = GROW_PAD * Math.max(x1 - x0, y1 - y0);
            const box: [number, number, number, number] = [
              Math.min(left, x0 - pad), Math.max(top, y1 + pad), Math.max(right, x1 + pad), Math.min(bottom, y0 - pad),
            ];
            board.setBoundingBox(equalUnits(box, board.canvasWidth, board.canvasHeight));
          }
        }
      } else if (data.panels[i].y.auto) {
        const extent = this.model!.extent(i);
        const [left, top, right, bottom] = board.getBoundingBox();
        if (extent) {
          const pad = (top - bottom) * 0.05;
          const grow = extent[0] < bottom || extent[1] > top;
          if (grow) board.setBoundingBox([left, Math.max(top, extent[1] + pad), right, Math.min(bottom, extent[0] - pad)]);
        }
      }
      board.update();
    });
  }

  setSelected(elements: Set<string>): void {
    this.selected = new Set(elements);
    for (const [id, els] of this.elements) {
      const on = elements.has(id);
      for (const el of els) {
        const base = this.widths.get(`${id}:${el.elType}`) ?? 1.2;
        const attributes = el.elType === 'point' ? { size: on ? base + 2 : base } : { strokeWidth: on ? base + 2 : base };
        el.setAttribute(attributes as Partial<JXG.GeometryElementAttributes>);
      }
    }
    for (const el of this.element.querySelectorAll<HTMLElement>('.nk-legend-entry, .nk-param')) {
      el.classList.toggle('nk-selected', elements.has(el.dataset.napkinId!));
    }
  }

  private teardown(): void {
    window.clearTimeout(this.pending);
    for (const board of this.boards) JXG.JSXGraph.freeBoard(board);
    this.boards = [];
    this.elements.clear();
    this.widths.clear();
    this.tickUpdates = [];
  }

  destroy(): void {
    this.teardown();
    this.element.remove();
  }
}

type LabelText = (this: unknown, tick: unknown, zero: unknown, value: unknown) => string;

/** JSXGraph's own tick labels with a decimal comma. */
function commaLabels(this: unknown, tick: unknown, zero: unknown, value: unknown): string {
  const original = (JXG.Ticks.prototype as unknown as { generateLabelText: LabelText }).generateLabelText;
  return String(original.call(this, tick, zero, value)).replace('.', ',');
}

/** Padding in user units: `px` pixels before the data, `after` of the span
 * after it, for a data span drawn into `size` pixels. */
function edgePads(span: number, size: number, px: number, after: number): [number, number] {
  const before = (px * (1 + after) * span) / Math.max(size - px, 1);
  return [before, span * after];
}

function span(axis: PlotAxis): number {
  return toDisplay(axis, axis.max) - toDisplay(axis, axis.min);
}

function div(className: string, html = ''): HTMLDivElement {
  const el = document.createElement('div');
  el.className = className;
  el.innerHTML = html;
  return el;
}
