// Server-rendered SVG (circuit, pinout): click an element, or drag a rectangle
// to select every element it touches. On touch, vertical drags scroll and
// horizontal drags select.

import type { BlockContext, BlockItem, BlockRenderer } from '../types';

const PT = 4 / 3; // px per pt
const SCALE = 1.25; // figures read better slightly larger than print size
const DRAG = 6; // px before a press becomes a rectangle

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
      // Thin strokes are hard to hit: the whole box of the element counts.
      const box = boxRect(el, 'nk-hitbox', 2);
      if (box) el.insertBefore(box, el.firstChild);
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
  const halo = boxRect(el, 'nk-halo', 2);
  if (halo) el.parentNode?.insertBefore(halo, el);
}

/** A rounded rectangle around the element's box, in its coordinate system
 * (valid inside the element or as its sibling). Null if it is not laid out. */
function boxRect(el: SVGGraphicsElement, className: string, pad: number): SVGRectElement | null {
  if (typeof el.getBBox !== 'function') return null;
  let box: DOMRect;
  try {
    box = el.getBBox();
  } catch {
    return null; // not rendered (e.g. display: none)
  }
  if (!box.width && !box.height) return null;
  const rect = document.createElementNS('http://www.w3.org/2000/svg', 'rect');
  rect.setAttribute('class', className);
  rect.setAttribute('x', String(box.x - pad));
  rect.setAttribute('y', String(box.y - pad));
  rect.setAttribute('width', String(box.width + 2 * pad));
  rect.setAttribute('height', String(box.height + 2 * pad));
  rect.setAttribute('rx', '3');
  return rect;
}
