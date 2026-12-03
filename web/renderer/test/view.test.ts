import { beforeEach, describe, expect, it } from 'vitest';
import '../src/index';
import type { NapkinView } from '../src/view';
import { equalUnits, PlotModel } from '../src/plotmodel';
import type { PlotData } from '../src/types';

const SVG = `<svg width='100pt' height='50pt' viewBox='0 0 100 50'>
  <g data-napkin-id='R1'><path d='M0 0L10 0'/></g>
  <g data-napkin-id='C1'><path d='M20 0L30 0'/></g></svg>`;

function view(): NapkinView {
  document.body.innerHTML = '<napkin-view></napkin-view>';
  return document.querySelector('napkin-view') as NapkinView;
}

function events(el: Element, type: string): unknown[] {
  const seen: unknown[] = [];
  el.addEventListener(type, (e) => seen.push((e as CustomEvent).detail));
  return seen;
}

function tap(target: Element, init: PointerEventInit = {}): void {
  target.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, button: 0, ...init }));
  target.dispatchEvent(new PointerEvent('pointerup', { bubbles: true, button: 0, ...init }));
}

describe('<napkin-view>', () => {
  let v: NapkinView;
  beforeEach(() => {
    v = view();
  });

  it('shows an empty state until items arrive', () => {
    expect(v.querySelector('.nk-empty')).not.toBeNull();
    v.load({ items: [{ id: 'c', kind: 'circuit', rev: 1, svg: SVG, info: {} }] });
    expect(v.querySelector('.nk-empty')).toBeNull();
  });

  it('selects SVG elements by id and shows their info', () => {
    const selected = events(v, 'napkin-select');
    const rendered = events(v, 'napkin-rendered');
    v.load({
      items: [{
        id: 'c', kind: 'circuit', rev: 3, svg: SVG,
        info: { R1: { title: 'R1', summary: 'resistor, 1kΩ', refs: [{ label: 'ds', title: 'Datasheet', url: 'https://example.com' }] } },
      }],
    });
    expect(rendered).toEqual([{ id: 'c', rev: 3, error: null }]);
    tap(v.querySelector('[data-napkin-id="R1"] path')!);
    expect(selected).toEqual([{ ids: ['c/R1'] }]);
    const card = v.querySelector('.nk-info') as HTMLElement;
    expect(card.hidden).toBe(false);
    expect(card.textContent).toContain('resistor, 1kΩ');
    expect(card.querySelector('a')!.getAttribute('href')).toBe('https://example.com');
    tap(v.querySelector('[data-napkin-id="C1"] path')!, { shiftKey: true });
    expect(selected.at(-1)).toEqual({ ids: ['c/R1', 'c/C1'] });
    tap(v.querySelector('svg')!);
    expect(selected.at(-1)).toEqual({ ids: [] });
  });

  it('draws plot data with JSXGraph whatever the kind, the rest as SVG', () => {
    const data = { x: { var: 'x', min: 0, max: 1 }, params: [], panels: [] };
    v.load({
      items: [
        { id: 'b', kind: 'band', rev: 1, data, info: {} },
        { id: 'p', kind: 'pinout', rev: 1, svg: SVG, data: { part: 'x' }, info: {} },
      ],
    });
    expect(v.querySelector('[data-block="b"] .nk-figure')!.className).toBe('nk-figure nk-plot');
    expect(v.querySelector('[data-block="p"] .nk-figure')!.className).toBe('nk-figure nk-svg');
  });

  it('turns KaTeX \\htmlId into clickable data-napkin-id', () => {
    const selected = events(v, 'napkin-select');
    v.load({ items: [{ id: 'm', kind: 'math', rev: 1, data: { tex: '\\htmlId{tau}{\\tau} = RC' }, info: {} }] });
    const tau = v.querySelector('[data-napkin-id="tau"]') as HTMLElement;
    expect(tau).not.toBeNull();
    expect(v.querySelector('#tau')).toBeNull(); // ids must not leak into the page
    tau.click();
    expect(selected).toEqual([{ ids: ['m/tau'] }]);
  });

  it('reports KaTeX errors', () => {
    const rendered = events(v, 'napkin-rendered');
    v.load({ items: [{ id: 'm', kind: 'math', rev: 2, data: { tex: '\\notacommand' }, info: {} }] });
    const [report] = rendered as { error: string }[];
    expect(report.error).toContain('Undefined control sequence');
    expect(v.querySelector('.nk-error')).not.toBeNull();
  });

  it('renders prose with math and keeps item order on upsert', () => {
    v.load({ items: [{ id: 'p1', kind: 'prose', text: '# Title\n\nWith $\\tau$.' }] });
    expect(v.querySelector('.nk-prose h1')!.textContent).toBe('Title');
    expect(v.querySelector('.nk-prose .katex')).not.toBeNull();
    v.upsert({ id: 'c', kind: 'circuit', rev: 1, svg: SVG, info: {} }, 0);
    expect([...v.querySelectorAll('.nk-item')].map((s) => (s as HTMLElement).dataset.block)).toEqual(['c', 'p1']);
    v.upsert({ id: 'c', kind: 'circuit', rev: 2, svg: SVG.replace('R1', 'R2'), info: {} }, 0);
    expect(v.querySelector('[data-napkin-id="R2"]')).not.toBeNull();
    v.removeItem('c');
    expect(v.querySelectorAll('.nk-item')).toHaveLength(1);
  });

  it('applies a selection from another viewer without emitting', () => {
    const selected = events(v, 'napkin-select');
    v.load({ items: [{ id: 'c', kind: 'circuit', rev: 1, svg: SVG, info: {} }] });
    v.setSelection(['c/C1']);
    expect(v.querySelector('[data-napkin-id="C1"]')!.classList.contains('nk-selected')).toBe(true);
    expect(selected).toEqual([]);
  });
});

describe('PlotModel', () => {
  const data: PlotData = {
    x: { var: 't', min: 0, max: 0.005, scale: 1e-3, unit: 's', label: 't', ticks: [[2, '2'], [1, '\\tau', 'tau']] },
    params: [
      { name: 'R', value: 1000, min: 100, max: 10000, unit: 'Ω' },
      { name: 'C', expr: '1u' },
      { name: 'tau', expr: 'R*C' },
    ],
    panels: [{
      y: { min: 0, max: 5, scale: 1, unit: 'V', label: 'u', auto: true, ticks: null },
      f: [{ id: 'u', expr: '5*(1 - exp(-t/tau))', label: 'u', color: '#000', style: 'solid', domain: ['0', '4ms'], at: 'tau' }],
      points: [{ id: 'p', x: 'tau', y: '5*(1 - exp(-1))', label: '\\tau' }],
      lines: [{ id: 'T', kind: 'segment', coords: ['0', '1', 'tau', '1'], style: 'dim', label: '\\tau', color: '#111' }],
      impulses: [],
    }],
    legend: false,
  };

  it('evaluates constants after sliders, in display units', () => {
    const model = new PlotModel(data);
    expect(model.env.tau).toBeCloseTo(1e-3);
    expect(model.y('u', 1)).toBeCloseTo(5 * (1 - Math.exp(-1))); // t = 1 ms
    expect(model.point('p')[0]).toBeCloseTo(1); // tau = 1 ms
    model.set('R', 2000);
    expect(model.env.tau).toBeCloseTo(2e-3);
    expect(model.point('p')[0]).toBeCloseTo(2);
  });

  it('finds the extent of the curves within their domain', () => {
    const [lo, hi] = new PlotModel(data).extent()!;
    expect(lo).toBeCloseTo(0);
    expect(hi).toBeCloseTo(5 * (1 - Math.exp(-4)), 3); // the domain ends at 4 ms
  });

  it('places labels and lines, following the sliders', () => {
    const model = new PlotModel(data);
    expect(model.y('u', 4.5)).toBeNaN();
    expect(model.domain('u')).toEqual([0, 4]);
    expect(model.labelAt('u')![0]).toBeCloseTo(1);
    model.set('R', 3000);
    expect(model.line('T')).toEqual([0, 1, expect.closeTo(3), 1]);
  });

  it('moves a tick at an expression with the sliders, and only that one', () => {
    const model = new PlotModel(data);
    expect(model.ticks(data.x)).toEqual([2, expect.closeTo(1)]);
    model.set('R', 3000);
    expect(model.ticks(data.x)).toEqual([2, expect.closeTo(3)]);
  });
});

describe('PlotModel arcs', () => {
  const axis = { min: -2, max: 2, scale: 1, unit: null, label: '', ticks: [] };
  const data: PlotData = {
    x: { ...axis, var: 'x' },
    params: [{ name: 'a', value: 3, min: -3, max: 3 }],
    panels: [{
      y: { ...axis, auto: false },
      f: [], points: [], lines: [], impulses: [],
      arcs: [{ id: 'phi', at: ['1', '0'], r: '0.5', from: '0', to: 'a', label: '\\phi' }],
    }],
    legend: false,
    aspect: 'equal',
  };

  it('sweeps the short way round, following the sliders', () => {
    const model = new PlotModel(data);
    expect(model.arc('phi').sweep).toBeCloseTo(3);
    expect(model.arcPoint('phi', 0)).toEqual([1.5, 0]);
    model.set('a', -3);
    expect(model.arc('phi').sweep).toBeCloseTo(-3);
    model.set('a', 3.5); // past pi: the other way round
    expect(model.arc('phi').sweep).toBeCloseTo(3.5 - 2 * Math.PI);
    const [x, y] = model.arcPoint('phi', 1, 2);
    expect(x).toBeCloseTo(1 + Math.cos(3.5));
    expect(y).toBeCloseTo(Math.sin(3.5));
  });

  it('finds the box holding the arcs', () => {
    const [x0, x1, y0, y1] = new PlotModel(data).shapes()!;
    expect(x0).toBeCloseTo(1 + 0.5 * Math.cos(3));
    expect(x1).toBeCloseTo(1.5);
    expect(y0).toBeCloseTo(0);
    expect(y1).toBeCloseTo(0.5);
  });

  it('grows a box on one axis for equal units', () => {
    expect(equalUnits([0, 1, 4, 0], 400, 200)).toEqual([0, 1.5, 4, -0.5]);
    expect(equalUnits([0, 4, 1, 0], 200, 200)).toEqual([-1.5, 4, 2.5, 0]);
  });
});

describe('PlotModel with log axes, sequences and impulses', () => {
  const data: PlotData = {
    x: { var: 'n', min: 1, max: 1000, scale: 1, unit: null, label: 'n', log: true, ticks: [[1, '10^{0}'], [1000, '10^{3}']] },
    params: [{ name: 'a', value: 0.5, min: 0.1, max: 0.9 }],
    panels: [
      {
        y: { min: 0.01, max: 100, scale: 1, unit: null, label: '', log: true, auto: true, ticks: null },
        f: [{ id: 'g', expr: '1/n', label: 'g', color: '#000', style: 'solid' }],
        points: [], lines: [], impulses: [],
      },
      {
        y: { min: -1, max: 1, scale: 1, unit: null, label: '', auto: true, ticks: null },
        f: [{ id: 'x', expr: 'a^n', label: 'x', color: '#000', style: 'solid', stem: '1', domain: ['1', '5'] }],
        points: [], lines: [], impulses: [{ id: 'd', at: '10', weight: '-a', label: '(a)' }],
      },
    ],
    legend: false,
  };

  it('works in log10 on a log axis', () => {
    const model = new PlotModel(data);
    expect(model.domain('g')).toEqual([0, 3]);
    expect(model.y('g', 2)).toBeCloseTo(0); // 1/100 sits on the axis minimum, 0.01
  });

  it('places stems at multiples of the spacing and impulses at their weight', () => {
    const model = new PlotModel(data);
    expect(model.stems('x').map((d) => 10 ** d)).toEqual([1, 2, 3, 4, 5].map((n) => expect.closeTo(n)));
    expect(model.impulse('d')).toEqual([1, -0.5]);
    const [lo, hi] = model.extent(1)!;
    expect(lo).toBeCloseTo(-0.5);
    expect(hi).toBeCloseTo(0.5);
  });
});
