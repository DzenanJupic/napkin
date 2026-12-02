// KaTeX helpers shared by blocks: inline labels and id adoption.

import katex from 'katex';

/** Render TeX math to an HTML string; falls back to the source on error. */
export function renderTex(tex: string, displayMode = false): string {
  try {
    return katex.renderToString(tex, { displayMode, throwOnError: true, strict: 'ignore' });
  } catch {
    const span = document.createElement('span');
    span.textContent = tex;
    return span.outerHTML;
  }
}

/** KaTeX's \htmlId sets `id`, which must be unique per page; move it to
 * `data-napkin-id`, which is how every renderer marks clickable elements. */
export function adoptIds(root: Element): void {
  for (const el of root.querySelectorAll<HTMLElement>('[id]')) {
    el.dataset.napkinId = el.id;
    el.removeAttribute('id');
  }
}
