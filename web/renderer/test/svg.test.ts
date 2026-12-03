import { describe, expect, it } from 'vitest';
import { merged } from '../src/blocks/svg';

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
