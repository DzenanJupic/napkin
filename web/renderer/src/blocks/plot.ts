// plot: JSXGraph draws each panel; params with a range become sliders shared
// by all panels. The server sends the layout (ranges, scales, labels, ticks);
// see PlotData. A log axis is drawn in log10 coordinates with the server's
// decade ticks.
//
// The view depends on the board's size in pixels (room for the tick labels,
// equal units), so a board is drawn once its host has a size and fitted
// again whenever that changes. JSXGraph's own resizing would keep the first
// view, however small the host was then (an app's WebView still laying out).

import JXG from 'jsxgraph';
import { equalUnits, fromDisplay, PlotModel, toDisplay } from '../plotmodel';
import { renderTex } from '../tex';
import type {
  Anchor, BlockContext, BlockItem, BlockRenderer, PlotArc, PlotAxis, PlotBars, PlotCurve, PlotData, PlotLine, PlotPanel,
  PlotTick,
} from '../types';
import { formatSI } from '../units';

const PARAM_INTERVAL = 120; // ms between slider reports while dragging
const ASPECT = [1, 2.4]; // board width / height an equal-aspect plot may take
const MIN_SWEEP = (0.5 * Math.PI) / 180; // an arc this small is not drawn
const GROW_PAD = 0.1; // of the shapes' span, added when an equal-aspect view grows
const LABEL_OUT = 1.35; // an arc's label sits at this many radii
const LABEL_GAP = 4; // px between a segment and its label
const POINT_GAP = 5; // px between a point and its label, both ways
// px left of and below the data for the axes' tick labels (only the bottom panel labels x)
const ROOM_LEFT = 38;
const ROOM_BELOW = { last: 24, inner: 6 };
// px right of the data at least: half of a tick label like "500", which centres on the last tick.
const ROOM_RIGHT = 14;

const CURVE_STYLES = {
  solid: { strokeWidth: 2.5, dash: 0 },
  dashed: { strokeWidth: 2.5, dash: 2 },
  // JSXGraph's dots: zero-length dashes with round caps, spaced by the stroke width
  dotted: { strokeWidth: 2.5, dash: 7, lineCap: 'round', dashScale: true },
  thin: { strokeWidth: 1.2, dash: 0 },
  bold: { strokeWidth: 4, dash: 0 },
  // JSXGraph's long-short dash pattern: the nearest it has to a dash-dot line
  dashdot: { strokeWidth: 2.5, dash: 6 },
} as const;

let boards = 0;

type Box = [number, number, number, number]; // left, top, right, bottom (user units)
type Range = [number, number, number, number]; // x0, x1, y0, y1 the view keeps in sight (display units)

/** A panel: its board's host, the range it shows, and its board once the host has a size. */
interface Panel {
  spec: PlotPanel;
  host: HTMLElement;
  last: boolean; // the bottom panel, which labels the x axis
  range: Range;
  board?: JXG.Board;
  size?: string; // the host's size the view was fitted to
}

export class PlotBlock implements BlockRenderer {
  readonly element: HTMLElement;
  private panels: Panel[] = [];
  private observer: ResizeObserver | null = null;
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
    const { x } = data;
    this.panels = data.panels.map((spec, i) => {
      const frame = div(`nk-plot-frame${stacked ? ' nk-plot-stacked' : ''}`);
      const ylabel = div('nk-axis-label nk-ylabel', spec.y.label ? renderTex(spec.y.label) : '');
      const host = div('nk-board');
      host.id = `nk-board-${++boards}`;
      if (spec.y.size && spec.y.size !== 1) { // as the CSS has it, a plain panel is 16 : 10
        host.style.aspectRatio = `16 / ${(stacked ? 6.5 : 10) * spec.y.size}`;
      }
      if (data.aspect === 'equal') {
        host.classList.add('nk-equal');
        const ratio = span(x) / span(spec.y);
        host.style.aspectRatio = String(Math.min(Math.max(ratio, ASPECT[0]), ASPECT[1]));
      }
      const last = i === data.panels.length - 1;
      frame.append(ylabel, host);
      if (last) frame.append(div('nk-axis-label nk-xlabel', renderTex(x.label)));
      this.element.append(frame);
      const { y } = spec;
      const range: Range = [toDisplay(x, x.min), toDisplay(x, x.max), toDisplay(y, y.min), toDisplay(y, y.max)];
      return { spec, host, last, range };
    });
    if (data.legend) this.element.append(this.legend(data));
    if (this.model.sliders.length) this.element.append(this.sliders(data));
    // Called once a host is laid out with a size, and whenever that size changes.
    this.observer = new ResizeObserver(() => this.layout(data));
    for (const panel of this.panels) this.observer.observe(panel.host);
    return null;
  }

  /** Draw the boards whose hosts have a size now, and fit every view to its board's size. */
  private layout(data: PlotData): void {
    let drawn = false;
    for (const panel of this.panels) {
      const { host } = panel;
      const [w, h] = [host.clientWidth, host.clientHeight];
      if (!host.isConnected || !w || !h || panel.size === `${w}x${h}`) continue;
      panel.size = `${w}x${h}`;
      if (panel.board) {
        panel.board.resizeContainer(w, h, true, true);
        panel.board.setBoundingBox(view(data, panel, w, h));
      } else {
        panel.board = this.draw(panel, data, view(data, panel, w, h));
        drawn = true;
      }
    }
    if (drawn) this.setSelected(this.selected);
  }

  private draw(panel: Panel, data: PlotData, box: Box): JXG.Board {
    const model = this.model!;
    const { x } = data;
    const { spec, last } = panel;
    const { y } = spec;
    const below = last ? ROOM_BELOW.last : ROOM_BELOW.inner;
    // A box (grid) keeps the axes at the data's lower and left edges, like the
    // static figure; middle axes stay at 0 and stick to the edge when 0 leaves the view.
    const comma = this.ctx.theme.decimal === 'comma';
    const grid = (data.axes ?? 'box') === 'box' || Boolean(x.log || y.log);
    // The room for the tick labels in a board's user units, however its view was fitted or zoomed since.
    const room = (board: JXG.Board, side: 'x' | 'y') => side === 'x' ? below / board.unitY : ROOM_LEFT / board.unitX;
    const axisFor = (axis: PlotAxis, labels: boolean, side: 'x' | 'y') => {
      const ticks = axis.ticks ?? (axis.log ? [] : null);
      return {
        ...(grid
          // As seen along the axis: the x axis' right side is below it.
          // anchorDist in user units: JSXGraph converts pixels with the wrong axis' unit.
          ? { position: 'fixed', anchor: side === 'x' ? 'right' : 'left', anchorDist: (axis: JXG.Line) => room(axis.board, side) }
          : { position: 'sticky', anchor: 'left right', anchorDist: 0 }),
        lastArrow: !grid,
        ticks: {
          label: { fontSize: 12 },
          // At the box's edge, 0 is a tick like any other; through 0 it is the origin.
          ...(grid ? { drawZero: true, ...GRID_LINES[side] } : { majorHeight: 10, minorHeight: 4, insertTicks: true }),
          // Explicit ticks replace the automatic ones (drawn below).
          ...(ticks || !labels ? { drawLabels: false } : {}),
          ...(ticks ? { majorHeight: 0, minorTicks: 0 } : {}),
          ...(comma ? { generateLabelText: commaLabels } : {}),
        },
      };
    };
    const board = JXG.JSXGraph.initBoard(panel.host.id, {
      boundingbox: box,
      axis: true,
      defaultAxes: { x: axisFor(x, last, 'x'), y: axisFor(y, true, 'y') },
      keepAspectRatio: false,
      resize: { enabled: false, throttle: 0 }, // layout() fits the view instead
      showCopyright: false,
      showNavigation: false,
      pan: { enabled: true, needTwoFingers: true },
      zoom: { wheel: true, needShift: true },
    } as Partial<JXG.BoardAttributes>);
    // The data area: the view without the label room, where a box has its axes.
    const area = (): Box => {
      const [left, top, right, bottom] = board.getBoundingBox();
      return grid ? [left + room(board, 'y'), top, right, bottom + room(board, 'x')] : [left, top, right, bottom];
    };
    if (grid) {
      const axes = board.defaultAxes as unknown as Record<'x' | 'y', JXG.Axis>;
      for (const side of ['x', 'y'] as const) insideArea(axes[side].defaultTicks, side, area);
      board.fullUpdate(); // the ticks were made before: without it, labels in the label room stay until a resize
    }
    this.ticks(board, 'x', x, last, grid ? area : null);
    this.ticks(board, 'y', y, true, grid ? area : null);
    for (const line of spec.lines) this.line(board, line, area);
    for (const arc of spec.arcs ?? []) this.arc(board, arc);
    for (const bars of spec.bars ?? []) this.bars(board, bars, y);
    for (const curve of spec.f) if (curve.fill) this.fill(board, curve);
    for (const curve of spec.f) {
      const style = CURVE_STYLES[curve.style ?? 'solid'];
      const attrs = { strokeColor: curve.color, highlightStrokeColor: curve.color, name: '' };
      if (curve.stem) {
        this.stems(board, curve.id, attrs, curve.marks ?? false);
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
          display: 'html', ...corner(curve.anchor ?? 'south west'), fixed: true, highlight: false,
          cssStyle: `color:${curve.color}`,
        });
      }
    }
    for (const imp of spec.impulses) {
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
    for (const point of spec.points) {
      const p = board.create('point', [() => model.point(point.id)[0], () => model.point(point.id)[1]], {
        fixed: true,
        size: 3,
        strokeColor: '#111',
        fillColor: point.open ? '#fff' : '#111', // hollow: the value a jump leaves
        name: point.label ? renderTex(point.label) : '',
        withLabel: Boolean(point.label),
        label: { display: 'html', ...corner(point.anchor ?? 'south east', POINT_GAP) },
        showInfobox: false,
      }) as JXG.Point;
      p.on('down', () => this.ctx.select([point.id], false));
      this.mark(point.id, p, 3);
    }
    return board;
  }

  /** A sequence: a stem and a dot per sample (or the dots alone), all one element. */
  private stems(board: JXG.Board, id: string, attrs: Record<string, unknown>, marks: boolean): void {
    const model = this.model!;
    const xAxis = model.data.x;
    for (const xd of model.stems(id)) {
      const top = () => model.y(id, xd);
      const dot = board.create('point', [xd, top], {
        ...attrs, fillColor: attrs.strokeColor, size: marks ? 2 : 3, fixed: true, withLabel: false, showInfobox: false, highlight: false,
      }) as JXG.GeometryElement;
      const parts = [dot];
      if (!marks) {
        parts.unshift(board.create('segment', [[xd, 0], [xd, top]], {
          ...attrs, strokeWidth: 2, fixed: true, highlight: false,
        }) as JXG.GeometryElement);
      }
      for (const el of parts) {
        el.on('down', () => {
          this.ctx.select([id], false);
          this.ctx.probe(id, fromDisplay(xAxis, xd));
        });
        this.mark(id, el, el === dot ? 3 : 2);
      }
    }
  }

  /** The shaded area of a curve with `fill`: down to 0 (over its domain or [a, b])
   * or down to another curve. Recomputed on every update, so it follows sliders. */
  private fill(board: JXG.Board, curve: PlotCurve): void {
    const model = this.model!;
    const SAMPLES = 200;
    const area = board.create('curve', [[], []], {
      fillColor: curve.color, fillOpacity: 0.2, strokeWidth: 0, highlight: false, fixed: true,
    }) as JXG.Curve;
    area.updateDataArray = function (this: JXG.Curve) {
      const other = typeof curve.fill === 'string' ? curve.fill : null;
      let [lo, hi] = model.domain(curve.id);
      const span = other ? model.domain(other) : model.fillSpan(curve.id);
      const spans = span ? [span] : [];
      for (const [a, b] of spans) [lo, hi] = [Math.max(lo, a), Math.min(hi, b)];
      const xs: number[] = [];
      for (let k = 0; hi > lo && k <= SAMPLES; k++) xs.push(lo + ((hi - lo) * k) / SAMPLES);
      const upper = xs.map((xd) => model.y(curve.id, xd));
      const lower = xs.map((xd) => (other ? model.y(other, xd) : 0));
      this.dataX = [...xs, ...[...xs].reverse()];
      this.dataY = [...upper, ...lower.reverse()];
    };
    board.update();
    area.on('down', () => this.ctx.select([curve.id], false));
  }

  /** A histogram or bar chart: filled rectangles from 0, all one element. */
  private bars(board: JXG.Board, bars: PlotBars, y: PlotAxis): void {
    const { x } = this.model!.data;
    for (const [x0, x1, h] of bars.rects) {
      const [a, b, top] = [toDisplay(x, x0), toDisplay(x, x1), toDisplay(y, h)];
      const rect = board.create('polygon', [[a, 0], [b, 0], [b, top], [a, top]], {
        fillColor: bars.color, fillOpacity: 0.35, highlight: false, fixed: true,
        vertices: { visible: false, fixed: true },
        borders: { strokeColor: bars.color, strokeWidth: 1.2, highlight: false, fixed: true },
      }) as JXG.Polygon;
      rect.on('down', () => this.ctx.select([bars.id], false));
      this.mark(bars.id, rect as unknown as JXG.GeometryElement, 1.2);
    }
  }

  /** Ticks at given positions with TeX labels (pi/2, tau, 10^3). Tick labels
   * are SVG text in JSXGraph, which cannot hold KaTeX, so the labels are HTML
   * texts that follow the axis. A log axis gets minor ticks too. `area` gives
   * a box's data area, at whose edges the axes are; null for middle axes. */
  private ticks(board: JXG.Board, axis: 'x' | 'y', spec: PlotAxis, labels: boolean, area: (() => Box) | null): void {
    const ticks: PlotTick[] | null = spec.ticks;
    if (!ticks) return;
    const grid = area !== null;
    const axisElement = board.defaultAxes[axis] as unknown as JXG.Line;
    // JSXGraph keeps this array and reads it on every update.
    const at = this.model!.ticks(spec);
    if (ticks.some((tick) => tick.length > 2)) {
      this.tickUpdates.push(() => at.splice(0, at.length, ...this.model!.ticks(spec)));
    }
    const height = grid ? -1 : 8;
    const made = [board.create('ticks', [axisElement, at], {
      drawLabels: false, drawZero: true, majorHeight: height, strokeOpacity: grid ? 0.15 : 1,
      ...(grid ? GRID_LINES[axis] : {}),
    })];
    if (spec.log) {
      const minor: number[] = [];
      for (let k = Math.floor(Math.log10(spec.min)); k <= Math.ceil(Math.log10(spec.max)); k++) {
        for (let m = 2; m < 10; m++) minor.push(toDisplay(spec, m * 10 ** k));
      }
      made.push(board.create('ticks', [axisElement, minor], { drawLabels: false, majorHeight: 4, strokeOpacity: 0.6 }));
    }
    if (area) for (const t of made) insideArea(t, axis, area);
    if (!labels) return;
    // Where the axis currently is: at the box's edge, or at 0 unless it sticks to an edge.
    const across = () => {
      const [left, top, right, bottom] = board.getBoundingBox();
      if (area) return axis === 'x' ? area()[3] : area()[0];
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
  /** A segment, or a line at constant x or y across the data area (`area`), as in the static figure. */
  private line(board: JXG.Board, line: PlotLine, area: () => Box): void {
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
    const edge = (i: number) => () => area()[i];
    const ends = line.kind === 'segment' ? [[c(0), c(1)], [c(2), c(3)]]
      : line.kind === 'x' ? [[c(0), edge(3)], [c(0), edge(1)]]
        : [[edge(0), c(0)], [edge(2), c(0)]];
    const el: JXG.GeometryElement = board.create('segment', ends, attrs);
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
      // Beside the line, at `pos` of the data area from its bottom or left
      // (default halfway), as in the static figure.
      const along = (i: number) => () => {
        const [left, top, right, bottom] = area();
        return i === 1 ? bottom + (line.pos ?? 0.5) * (top - bottom) : left + (line.pos ?? 0.5) * (right - left);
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
    for (const curve of data.panels.flatMap((p) => p.f).filter((c) => c.label)) { // "": unlisted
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
   * and an equal-aspect view, to keep the curves and shapes in sight. */
  private redraw(data: PlotData): void {
    if (!this.model) return;
    for (const update of this.tickUpdates) update();
    this.panels.forEach((panel, i) => {
      const { board } = panel;
      if (!board) return;
      const range = this.grown(data, i, panel.range, board.getBoundingBox());
      if (range !== panel.range) {
        panel.range = range;
        board.setBoundingBox(view(data, panel, board.canvasWidth, board.canvasHeight));
      }
      board.update();
    });
  }

  /** Panel i's range grown to what the sliders moved out of sight: an
   * automatic y range to the curves, an equal-aspect view to its shapes
   * (`shown`: what the board shows now). The same range if nothing left. */
  private grown(data: PlotData, i: number, range: Range, shown: Box): Range {
    const [x0, x1, y0, y1] = range;
    if (data.aspect === 'equal') {
      const shapes = this.model!.shapes(i);
      const [left, top, right, bottom] = shown;
      if (!shapes) return range;
      const [sx0, sx1, sy0, sy1] = shapes;
      if (sx0 >= left && sx1 <= right && sy0 >= bottom && sy1 <= top) return range;
      const pad = GROW_PAD * Math.max(sx1 - sx0, sy1 - sy0);
      return [Math.min(x0, sx0 - pad), Math.max(x1, sx1 + pad), Math.min(y0, sy0 - pad), Math.max(y1, sy1 + pad)];
    }
    const extent = data.panels[i].y.auto ? this.model!.extent(i) : null;
    if (!extent || (extent[0] >= y0 && extent[1] <= y1)) return range;
    const pad = (y1 - y0) * 0.05;
    return [x0, x1, Math.min(y0, extent[0] - pad), Math.max(y1, extent[1] + pad)];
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
    this.observer?.disconnect();
    this.observer = null;
    for (const { board } of this.panels) if (board) JXG.JSXGraph.freeBoard(board);
    this.panels = [];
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
/** JSXGraph text anchors for a label's corner at its point, `gap` px off it. */
function corner(anchor: Anchor, gap = 0) {
  const [y, x] = anchor.split(' ');
  return {
    anchorX: x === 'west' ? 'left' : 'right',
    anchorY: y === 'south' ? 'bottom' : 'top',
    offset: [x === 'west' ? gap : -gap, y === 'south' ? gap : -gap],
  } as const;
}

function commaLabels(this: unknown, tick: unknown, zero: unknown, value: unknown): string {
  const original = (JXG.Ticks.prototype as unknown as { generateLabelText: LabelText }).generateLabelText;
  return String(original.call(this, tick, zero, value)).replace('.', ',');
}

/** A box's grid lines run from their axis into the data area only, not through
 * the other axis' labels. Seen along the axis, the x axis' data area is on its
 * left, the y axis' on its right. */
const GRID_LINES = {
  x: { majorTickEndings: [1, 0], ignoreInfiniteTickEndings: false },
  y: { majorTickEndings: [0, 1], ignoreInfiniteTickEndings: false },
} as const;

/** Keeps a box's ticks, their grid lines and labels out of the label room: they
 * start where the data area does. JSXGraph places ticks between bounds it takes
 * from the visible part of the axis (signed user units from the ticks' zero);
 * the lower one is moved to the data area's edge. */
function insideArea(ticks: JXG.Ticks, axis: 'x' | 'y', area: () => Box): void {
  type Bounds = { lower: number; upper: number };
  const t = ticks as unknown as { getLowerAndUpperBounds: (zero: JXG.Coords, type?: string) => Bounds };
  const own = t.getLowerAndUpperBounds.bind(ticks);
  t.getLowerAndUpperBounds = (zero, type) => {
    const bounds = own(zero, type);
    const [left, , , bottom] = area();
    const [start, unit] = axis === 'x' ? [left, ticks.board.unitX] : [bottom, ticks.board.unitY];
    const from = start - zero.usrCoords[axis === 'x' ? 1 : 2] - 1 / unit; // a tick on the edge stays
    bounds.lower = Math.max(bounds.lower, from);
    return bounds;
  };
}

/** What a panel drawn into w × h pixels shows: its range, the room for the
 * axes' tick labels left of and below it, and a little air above and right. */
function view(data: PlotData, panel: Panel, w: number, h: number): Box {
  const [x0, x1, y0, y1] = panel.range;
  const [padL, padR] = edgePads(x1 - x0, w, ROOM_LEFT, 0.02, ROOM_RIGHT);
  const [padB, padT] = edgePads(y1 - y0, h, panel.last ? ROOM_BELOW.last : ROOM_BELOW.inner, 0.03);
  const box: Box = [x0 - padL, y1 + padT, x1 + padR, y0 - padB];
  return data.aspect === 'equal' ? equalUnits(box, w, h) : box;
}

/** Padding in user units: `px` pixels before the data, `after` of the span
 * after it but at least `least` pixels, for a data span drawn into `size`
 * pixels. A board too small for the room gives the data half of it. */
function edgePads(span: number, size: number, px: number, after: number, least = 0): [number, number] {
  const room = Math.max(size - px, px); // for the data and the air after it
  const air = Math.max((room * after) / (1 + after), least);
  const unit = Math.max(room - air, room / 2) / span; // px per user unit
  return [px / unit, air / unit];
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
