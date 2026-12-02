// The card under a block that explains what the user selected in it.

import type { Info } from './types';

const COMPACT = 4; // above this many elements, one line each

export function renderInfo(card: HTMLElement, infos: Info[]): void {
  card.innerHTML = '';
  card.hidden = infos.length === 0;
  const compact = infos.length > COMPACT;
  for (const info of infos) {
    const item = el('div', 'nk-info-item');
    const head = el('div', 'nk-info-title', info.title);
    item.append(head);
    if (info.summary) item.append(el('div', 'nk-info-summary', info.summary));
    if (!compact && info.lines?.length) {
      const list = el('ul', 'nk-info-lines');
      for (const line of info.lines) list.append(el('li', '', line));
      item.append(list);
    }
    if (!compact && info.refs?.length) {
      const refs = el('div', 'nk-info-refs', 'Sources: ');
      info.refs.forEach((ref, i) => {
        const a = el('a', '', ref.label) as HTMLAnchorElement;
        a.href = ref.url;
        a.title = ref.title;
        a.target = '_blank';
        a.rel = 'noopener';
        refs.append(...(i ? [', ', a] : [a]));
      });
      item.append(refs);
    }
    card.append(item);
  }
}

function el(tag: string, className: string, text = ''): HTMLElement {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text) node.textContent = text;
  return node;
}
