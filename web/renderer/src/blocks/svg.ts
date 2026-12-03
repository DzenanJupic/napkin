// Server-rendered SVG (circuit, pinout): click an element, or drag a rectangle
// to select every element it touches. On touch, vertical drags scroll and
// horizontal drags select.

import type { BlockContext, BlockItem, BlockRenderer } from '../types';

const PT = 4 / 3; // px per pt
const SCALE = 1.25; // figures read better slightly larger than print size
const DRAG = 6; // px before a press becomes a rectangle
const COMPACT = 48; // pt: an element at most this wide or tall is outlined by its box,
const THIN = 12; // pt: unless a stroke of it slants (is thicker than this both ways)
const FLAT = 3; // pt: or is longer than COMPACT and bends by more than this
const SVG_NS = 'http://www.w3.org/2000/svg';
const SHAPES = 'path, line, polyline, polygon, circle, ellipse, rect';
const GLYPHS = 'use, text';

export class SvgBlock implements BlockRenderer {
  readonly element: HTMLElement;
  private selected = new Set<string>();

  constructor(private ctx: BlockContext) {
    this.element = document.createElement('div');
    this.element.className = 'nk-figure nk-svg';
    this.element.addEventListener('pointerdown', (e) => this.press(e));
  }

  render(item: BlockItem): string | null {
    this.element.innerHTML = item.svg ?? '';
    const svg = this.element.querySelector('svg');
    if (!svg) return 'no SVG in block';
    const width = parseFloat(svg.getAttribute('width') ?? '0');
    if (width) svg.style.width = `${width * PT * SCALE}px`;
    svg.removeAttribute('width');
    svg.removeAttribute('height');
    for (const el of svg.querySelectorAll<SVGGraphicsElement>('[data-napkin-id]')) {
      el.classList.add('nk-hit');
      // Thin strokes are hard to hit: a box or a wide band around the ink counts.
      el.prepend(...outline(el, el, 'nk-hitbox'));
    }
    this.setSelected(this.selected);
    return null;
  }

  setSelected(elements: Set<string>): void {
    this.selected = new Set(elements);
    for (const halo of this.element.querySelectorAll('.nk-halo')) halo.remove();
    for (const el of this.element.querySelectorAll<SVGGraphicsElement>('[data-napkin-id]')) {
      const on = elements.has(el.dataset.napkinId!);
      el.classList.toggle('nk-selected', on);
      if (on) addHalo(el);
    }
  }

  destroy(): void {
    this.element.remove();
  }

  private press(down: PointerEvent): void {
    if (down.button !== 0) return;
    const start = { x: down.clientX, y: down.clientY };
    const touch = down.pointerType === 'touch';
    let rect: HTMLDivElement | null = null;
    const move = (e: PointerEvent) => {
      const dx = e.clientX - start.x;
      const dy = e.clientY - start.y;
      if (!rect) {
        if (Math.hypot(dx, dy) < DRAG) return;
        if (touch && Math.abs(dy) > Math.abs(dx)) return finish(); // a scroll, not a selection
        rect = document.createElement('div');
        rect.className = 'nk-rubber';
        this.element.append(rect);
        this.element.setPointerCapture(down.pointerId);
      }
      e.preventDefault();
      const box = this.element.getBoundingClientRect();
      Object.assign(rect.style, {
        left: `${Math.min(start.x, e.clientX) - box.left}px`,
        top: `${Math.min(start.y, e.clientY) - box.top}px`,
        width: `${Math.abs(dx)}px`,
        height: `${Math.abs(dy)}px`,
      });
    };
    const up = (e: PointerEvent) => {
      if (rect) {
        const r = rect.getBoundingClientRect();
        const hits = [...this.element.querySelectorAll<SVGGraphicsElement>('[data-napkin-id]')]
          .filter((el) => intersects(el.getBoundingClientRect(), r))
          .map((el) => el.dataset.napkinId!);
        this.ctx.select(hits, e.shiftKey);
      } else {
        const hit = (e.target as Element).closest?.('[data-napkin-id]') as HTMLElement | null;
        this.ctx.select(hit ? [hit.dataset.napkinId!] : [], e.shiftKey || e.ctrlKey || e.metaKey);
      }
      finish();
    };
    const finish = () => {
      rect?.remove();
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', up);
      window.removeEventListener('pointercancel', finish);
    };
    window.addEventListener('pointermove', move, { passive: false });
    window.addEventListener('pointerup', up);
    window.addEventListener('pointercancel', finish);
  }
}

function intersects(a: DOMRect, b: DOMRect): boolean {
  return a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom;
}

/** A highlight behind the element. */
function addHalo(el: SVGGraphicsElement): void {
  const space = el.parentNode as SVGGraphicsElement | null;
  if (space) el.before(...outline(el, space, 'nk-halo'));
}

/** What traces an element, in the coordinate system of `space` (the element
 * itself, or its parent for a sibling). A compact element gets its box. A
 * sparse or slanted one (a diagonal, a curve, a field line) gets a band along each stroke,
 * a box per small closed shape and per glyph, so that its box does not cover
 * its neighbours. Empty if the element is not laid out. */
function outline(el: SVGGraphicsElement, space: SVGGraphicsElement,
                 className: string): SVGElement[] {
  const box = bbox(el);
  if (!box) return [];
  if (Math.min(box.width, box.height) <= COMPACT && !slanted(el)) return [rect(box, className)];
  const toSpace = space.getScreenCTM()?.inverse();
  if (!toSpace) return [rect(box, className)];
  const ours = (part: Element) => !part.matches('.nk-hitbox, .nk-halo');
  const inSpace = (part: Element) => {
    const r = part.getBoundingClientRect();
    const a = new DOMPoint(r.left, r.top).matrixTransform(toSpace);
    const b = new DOMPoint(r.right, r.bottom).matrixTransform(toSpace);
    return new DOMRect(Math.min(a.x, b.x), Math.min(a.y, b.y), Math.abs(b.x - a.x),
                       Math.abs(b.y - a.y));
  };
  const bands: SVGElement[] = [];
  const bodies: DOMRect[] = []; // small closed shapes: the user clicks into them
  for (const shape of el.querySelectorAll<SVGGraphicsElement>(SHAPES)) {
    if (!ours(shape)) continue;
    const box = closed(shape) ? inSpace(shape) : null;
    if (box && Math.max(box.width, box.height) <= 2 * COMPACT) {
      bodies.push(box);
      continue;
    }
    const band = shape.cloneNode(false) as SVGGraphicsElement;
    const m = toSpace.multiply(shape.getScreenCTM() ?? new DOMMatrix());
    band.removeAttribute('style');
    band.removeAttribute('id');
    band.setAttribute('transform', `matrix(${m.a} ${m.b} ${m.c} ${m.d} ${m.e} ${m.f})`);
    band.setAttribute('class', `${className} nk-band`);
    bands.push(band);
  }
  const glyphs = [...el.querySelectorAll(GLYPHS)].filter(ours).map(inSpace);
  return [...bands, ...bodies.map((box) => rect(box, className)),
          ...merged(glyphs, 2).map((box) => rect(box, className, 1))];
}

/** Whether a stroke of the element slants or bends along its length: the
 * element's box would cover its neighbours (a diagonal branch, a long arc). */
export function slanted(el: Element): boolean {
  return [...el.querySelectorAll<SVGGraphicsElement>(SHAPES)].some((shape) => {
    if (closed(shape) || shape.matches('.nk-hitbox, .nk-halo')) return false;
    const box = bbox(shape);
    if (!box) return false;
    const thick = Math.min(box.width, box.height);
    return thick > THIN || (Math.max(box.width, box.height) > COMPACT && thick > FLAT);
  });
}

/** A closed outline (a box, a gate body, a dot) rather than a stroke along a path. */
export function closed(shape: Element): boolean {
  if (shape.localName === 'path') { // dvisvgm may end one with a stray moveto
    return /z\s*(m[\d\s.,+-]*)?$/i.test(shape.getAttribute('d') ?? '');
  }
  return ['rect', 'polygon', 'circle', 'ellipse'].includes(shape.localName);
}

/** Boxes, with those closer than `gap` joined: one box per word of a label. */
export function merged(boxes: DOMRect[], gap: number): DOMRect[] {
  const out: DOMRect[] = [];
  for (let box of boxes) {
    for (let k = out.length - 1; k >= 0; k--) {
      const o = out[k];
      if (box.left - gap < o.right && o.left - gap < box.right
          && box.top - gap < o.bottom && o.top - gap < box.bottom) {
        const left = Math.min(box.left, o.left);
        const top = Math.min(box.top, o.top);
        box = new DOMRect(left, top, Math.max(box.right, o.right) - left,
                          Math.max(box.bottom, o.bottom) - top);
        out.splice(k, 1);
        k = out.length; // the grown box may now touch ones already passed
      }
    }
    out.push(box);
  }
  return out;
}

/** The element's box in its own coordinate system, or null if it is not laid out. */
function bbox(el: SVGGraphicsElement): DOMRect | null {
  if (typeof el.getBBox !== 'function') return null;
  try {
    const box = el.getBBox();
    return box.width || box.height ? box : null;
  } catch {
    return null; // not rendered (e.g. display: none)
  }
}

/** A rounded rectangle around a box. */
function rect(box: DOMRect, className: string, pad = 2): SVGRectElement {
  const r = document.createElementNS(SVG_NS, 'rect');
  r.setAttribute('class', className);
  r.setAttribute('x', String(box.x - pad));
  r.setAttribute('y', String(box.y - pad));
  r.setAttribute('width', String(box.width + 2 * pad));
  r.setAttribute('height', String(box.height + 2 * pad));
  r.setAttribute('rx', '3');
  return r;
}
