import { describe, expect, it } from 'vitest';
import { closed, merged, slanted } from '../src/blocks/svg';

const box = (x: number, y: number, w: number, h: number) => new DOMRect(x, y, w, h);
const plain = (r: DOMRect) => [r.x, r.y, r.width, r.height];

describe('merged glyph boxes', () => {
  it('joins the glyphs of a word and keeps separate words apart', () => {
    const out = merged([box(0, 0, 5, 8), box(6, 0, 5, 8), box(30, 0, 5, 8)], 2);
    expect(out.map(plain)).toEqual([[0, 0, 11, 8], [30, 0, 5, 8]]);
  });

  it('rescans when a grown box reaches one already passed', () => {
    const out = merged([box(0, 0, 4, 4), box(10, 0, 4, 4), box(4, 0, 6, 4)], 1);
    expect(out.map(plain)).toEqual([[0, 0, 14, 4]]);
  });
});

describe('closed shapes', () => {
  const shape = (tag: string, d?: string) => {
    const el = document.createElementNS('http://www.w3.org/2000/svg', tag);
    if (d !== undefined) el.setAttribute('d', d);
    return el;
  };

  it('tells a body from a stroke', () => {
    expect(closed(shape('path', 'M139.4-135.3H179.3V-75.5H139.4Z'))).toBe(true);
    expect(closed(shape('path', 'M0 0L10 10z '))).toBe(true);
    expect(closed(shape('path', 'M-3.78-86.466V-74.654H276.882V-86.466ZM276.882-74.654')))
      .toBe(true);
    expect(closed(shape('path', 'M139.4-101.4L143.4-105.4L139.4-109.4'))).toBe(false);
    expect(closed(shape('circle'))).toBe(true);
    expect(closed(shape('line'))).toBe(false);
  });
});

describe('slanted strokes', () => {
  const NS = 'http://www.w3.org/2000/svg';
  const group = (...shapes: [string, string, DOMRect][]) => {
    const g = document.createElementNS(NS, 'g');
    for (const [tag, d, r] of shapes) {
      const el = document.createElementNS(NS, tag) as SVGGraphicsElement;
      el.setAttribute('d', d);
      el.getBBox = () => r;  // jsdom lays nothing out
      g.append(el);
    }
    return g;
  };

  it('finds a diagonal or curved stroke, not an axis-aligned one or a body', () => {
    expect(slanted(group(['path', 'M0 0L40 40', box(0, 0, 40, 40)]))).toBe(true);
    expect(slanted(group(['path', 'M0 0H40', box(0, -0.2, 40, 0.4)],
                         ['path', 'M0 0L4 4L0 8Z', box(0, 0, 4, 8)]))).toBe(false);
    expect(slanted(group(['path', 'M0 0H40V30H0Z', box(0, 0, 40, 30)]))).toBe(false);
    // a long, shallow arc slants; a small curved symbol (a gate, a pole's cross) does not
    expect(slanted(group(['path', 'M0 0C20 12 60 12 80 0', box(0, 0, 80, 9)]))).toBe(true);
    expect(slanted(group(['path', 'M0 0C5 4 10 4 20 0', box(0, 0, 20, 6)]))).toBe(false);
  });
});
