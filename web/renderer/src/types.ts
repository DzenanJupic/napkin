// What the server sends (docs/protocol.md).

export interface Theme {
  symbols: 'iec' | 'ieee';
  voltages: 'curved' | 'straight';
  decimal: 'point' | 'comma';
  units: 'slash' | 'in';
  axes: 'box' | 'middle';
  vectors: 'arrow' | 'bold' | 'plain';
  palette: string[];
  accent: string;
  helper: string;
}

export interface Info {
  title: string;
  summary?: string;
  lines?: string[];
  refs?: { label: string; title: string; url: string }[];
}

export interface BlockItem {
  id: string;
  kind: 'math' | 'plot' | 'circuit' | 'pinout' | string;
  rev: number;
  title?: string;
  svg?: string;
  data?: Record<string, unknown>;
  info: Record<string, Info>;
}

export interface ProseItem {
  id: string;
  kind: 'prose';
  text: string;
}

export type Item = BlockItem | ProseItem;

export interface Board {
  items: Item[];
  theme?: Theme;
  selection?: string[];
}

export interface PlotParam {
  name: string;
  // Sliders carry numbers; constants carry an expression over earlier params.
  value?: number;
  min?: number;
  max?: number;
  step?: number | null;
  unit?: string | null;
  label?: string;
  expr?: string;
}

/** [position in display units, TeX label], plus the position's expression
 * (SI units) when it depends on a param, so the tick follows the sliders. */
export type PlotTick = [number, string] | [number, string, string];

/** A label's corner at its point (TikZ anchor names). */
export type Anchor = 'south west' | 'south east' | 'north west' | 'north east';

export interface PlotCurve {
  id: string;
  expr: string;
  label: string;
  color: string;
  style: 'solid' | 'dashed' | 'dotted' | 'thin' | 'bold' | 'dashdot';
  at?: string; // x of an inline label
  anchor?: Anchor; // the label's corner at that point, as the server placed it
  domain?: [string, string];
  stem?: string; // a sequence: samples at multiples of this spacing
  marks?: boolean; // a sequence drawn as dots only, without stems
  fill?: boolean | string | [string, string]; // shaded area: to 0, to 0 over [a, b], or to another curve
}

export interface PlotLine {
  id: string;
  kind: 'x' | 'y' | 'segment';
  coords: string[]; // [x] | [y] | [x1, y1, x2, y2]
  style: 'helper' | 'dim' | 'solid' | 'arrow';
  label: string | null;
  color: string;
  side?: 'left' | 'right' | null; // of a segment's label, seen along it
  pos?: number | null; // where along a segment its label sits; default 0.5
}

/** An angle mark: an arc around `at` from angle `from` to `to` (radians) the
 * short way round, arrowhead at `to`. */
export interface PlotArc {
  id: string;
  at: [string, string];
  r: string;
  from: string;
  to: string;
  label: string | null;
}

/** A histogram or bar chart: rectangles [x from, x to, height] in SI units, from 0. */
export interface PlotBars {
  id: string;
  label: string;
  color: string;
  rects: [number, number, number][];
}

/** A Dirac impulse: an arrow at `at` with height `weight`. */
export interface PlotImpulse {
  id: string;
  at: string;
  weight: string;
  label: string;
}

/** An axis range in SI units. A log axis has scale 1 and is drawn in log10. */
export interface PlotAxis {
  min: number;
  max: number;
  scale: number;
  unit: string | null;
  label: string;
  log?: boolean;
  ticks: PlotTick[] | null;
}

export interface PlotPanel {
  y: PlotAxis & { auto: boolean; size?: number };
  f: PlotCurve[];
  points: { id: string; x: string; y: string; label: string; anchor?: Anchor; open?: boolean }[];
  lines: PlotLine[];
  arcs?: PlotArc[];
  impulses: PlotImpulse[];
  bars?: PlotBars[];
}

export interface PlotData {
  title?: string | null;
  x: PlotAxis & { var: string };
  params: PlotParam[];
  panels: PlotPanel[];
  legend: boolean;
  axes?: 'box' | 'middle';
  aspect?: 'equal' | null;
}

/** What a block renderer may tell the view. Element ids are local to the block. */
export interface BlockContext {
  theme: Theme;
  select(elements: string[], additive: boolean): void;
  param(name: string, value: number): void;
  probe(element: string, x: number): void;
}

export interface BlockRenderer {
  readonly element: HTMLElement;
  /** Render (or re-render) the item. Returns an error message, if any. */
  render(item: BlockItem): string | null;
  setSelected(elements: Set<string>): void;
  destroy(): void;
}
