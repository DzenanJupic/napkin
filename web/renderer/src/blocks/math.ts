// math: KaTeX. `\htmlId{name}{...}` subterms become clickable elements.

import katex from 'katex';
import type { BlockContext, BlockItem, BlockRenderer } from '../types';
import { adoptIds } from '../tex';

export class MathBlock implements BlockRenderer {
  readonly element: HTMLElement;

  constructor(private ctx: BlockContext) {
    this.element = document.createElement('div');
    this.element.className = 'nk-figure nk-math';
    this.element.addEventListener('click', (e) => {
      const hit = (e.target as Element).closest('[data-napkin-id]') as HTMLElement | null;
      this.ctx.select(hit ? [hit.dataset.napkinId!] : [], e.shiftKey || e.ctrlKey || e.metaKey);
    });
  }

  render(item: BlockItem): string | null {
    const tex = String(item.data?.tex ?? '');
    try {
      katex.render(tex, this.element, {
        displayMode: true,
        throwOnError: true,
        trust: (context) => context.command === '\\htmlId',
        strict: 'ignore',
      });
    } catch (e) {
      this.element.innerHTML = '';
      const box = document.createElement('div');
      box.className = 'nk-error';
      box.textContent = (e as Error).message;
      this.element.append(box);
      return (e as Error).message;
    }
    adoptIds(this.element);
    for (const el of this.element.querySelectorAll('[data-napkin-id]')) el.classList.add('nk-hit');
    return null;
  }

  setSelected(elements: Set<string>): void {
    for (const el of this.element.querySelectorAll<HTMLElement>('[data-napkin-id]')) {
      el.classList.toggle('nk-selected', elements.has(el.dataset.napkinId!));
    }
  }

  destroy(): void {
    this.element.remove();
  }
}
