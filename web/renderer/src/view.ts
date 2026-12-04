// <napkin-view>: blocks in, DOM out, events emitted. Embeds anywhere (the
// viewer, an MCP App, a static HTML export, an Android WebView). Light DOM:
// KaTeX fonts must be declared at document level, and the page's CSS
// variables (--nk-*) theme it.
//
// Events (CustomEvent detail):
//   napkin-select   {ids: ["rc/R1", ...]}         the selection changed
//   napkin-param    {block, name, value}          a slider moved
//   napkin-probe    {block, element, x}           a curve was clicked at x
//   napkin-rendered {id, rev, error}              a block finished rendering

import { MathBlock } from './blocks/math';
import { PlotBlock } from './blocks/plot';
import { renderMarkdown } from './blocks/prose';
import { SvgBlock } from './blocks/svg';
import { renderInfo } from './info';
import type { Board, BlockContext, BlockItem, BlockRenderer, Item, ProseItem, Theme } from './types';

const DEFAULT_THEME: Theme = {
  symbols: 'iec',
  voltages: 'curved',
  decimal: 'point',
  units: 'slash',
  axes: 'box',
  vectors: 'arrow',
  palette: ['#0072B2', '#D55E00', '#009E73', '#CC79A7', '#E69F00', '#56B4E9', '#000000'],
  accent: '#D55E00',
  helper: '#6B7280',
};

/** What draws a block follows from what the server sent: plot data (from `plot` and
 *  every kind compiled to it, such as `bode` or `band`) goes to JSXGraph, `math` to
 *  KaTeX, and the rest is server-made SVG. */
function rendererFor(block: BlockItem, ctx: BlockContext): BlockRenderer {
  if (block.kind === 'math') return new MathBlock(ctx);
  if (block.data && 'panels' in block.data) return new PlotBlock(ctx);
  return new SvgBlock(ctx);
}

interface Entry {
  item: Item;
  section: HTMLElement;
  renderer?: BlockRenderer;
  info?: HTMLElement;
}

export class NapkinView extends HTMLElement {
  private entries = new Map<string, Entry>();
  private selection: string[] = [];
  private theme: Theme = DEFAULT_THEME;
  private empty: HTMLElement | null = null;

  connectedCallback(): void {
    this.classList.add('napkin');
    if (!this.entries.size) this.showEmpty();
  }

  /** Replace everything with a board snapshot. */
  load(board: Board): void {
    for (const entry of this.entries.values()) this.drop(entry);
    this.entries.clear();
    this.theme = board.theme ?? DEFAULT_THEME;
    this.style.setProperty('--nk-accent', this.theme.accent);
    this.selection = board.selection ?? [];
    board.items.forEach((item, i) => this.upsert(item, i));
    if (!board.items.length) this.showEmpty();
    this.applySelection();
  }

  /** Add or replace one item at `index`. */
  upsert(item: Item, index = this.entries.size): void {
    this.empty?.remove();
    this.empty = null;
    const old = this.entries.get(item.id);
    if (old && old.item.kind === item.kind && old.renderer) {
      old.item = item;
      this.renderBlock(old, item as BlockItem);
      this.applySelection();
      return;
    }
    if (old) this.drop(old);
    const entry = this.create(item);
    this.entries.set(item.id, entry);
    const sections = [...this.children].filter((c) => c.classList.contains('nk-item'));
    const before = sections[index] ?? null;
    this.insertBefore(entry.section, before === entry.section ? null : before);
    if (entry.renderer) this.renderBlock(entry, item as BlockItem);
    this.applySelection();
  }

  removeItem(id: string): void {
    const entry = this.entries.get(id);
    if (!entry) return;
    this.drop(entry);
    this.entries.delete(id);
    this.selection = this.selection.filter((ref) => !ref.startsWith(`${id}/`));
    this.applySelection();
    if (!this.entries.size) this.showEmpty();
  }

  /** Set the selection, e.g. from another viewer; does not emit. */
  setSelection(ids: string[]): void {
    this.selection = [...ids];
    this.applySelection();
  }

  getSelection(): string[] {
    return [...this.selection];
  }

  /** The board as shown, in order: what `load` takes back, e.g. to save for offline. */
  snapshot(): Board {
    const items = [...this.children]
      .filter((c): c is HTMLElement => c.classList.contains('nk-item'))
      .map((section) => this.entries.get(section.dataset.block!)!.item);
    return { items, theme: this.theme, selection: this.getSelection() };
  }

  /** `esp/GPIO9: strapping pin …; esp/GPIO8: …`, as napkin_state words a selection. */
  describe(ids: string[]): string {
    return ids
      .map((ref) => {
        const slash = ref.indexOf('/');
        const item = this.entries.get(ref.slice(0, slash))?.item as BlockItem | undefined;
        const summary = item?.info?.[ref.slice(slash + 1)]?.summary;
        return summary ? `${ref}: ${summary}` : ref;
      })
      .join('; ');
  }

  private create(item: Item): Entry {
    const section = document.createElement('section');
    section.className = `nk-item nk-${item.kind}`;
    section.dataset.block = item.id;
    if (item.kind === 'prose') {
      section.innerHTML = renderMarkdown((item as ProseItem).text);
      section.classList.add('nk-prose');
      return { item, section };
    }
    const block = item as BlockItem;
    const ctx = this.context(block.id);
    const renderer = rendererFor(block, ctx);
    const head = document.createElement('header');
    head.className = 'nk-head';
    const info = document.createElement('div');
    info.className = 'nk-info';
    info.hidden = true;
    section.append(head, renderer.element, info);
    return { item, section, renderer, info };
  }

  private renderBlock(entry: Entry, item: BlockItem): void {
    const head = entry.section.querySelector('.nk-head')!;
    head.innerHTML = '';
    if (item.title) {
      const title = document.createElement('span');
      title.className = 'nk-title';
      title.textContent = item.title;
      head.append(title);
    }
    const id = document.createElement('span');
    id.className = 'nk-id';
    id.textContent = item.id;
    head.append(id);
    const error = entry.renderer!.render(item);
    this.emit('napkin-rendered', { id: item.id, rev: item.rev, error });
  }

  private context(block: string): BlockContext {
    return {
      theme: this.theme,
      select: (elements, additive) => {
        const refs = elements.map((e) => `${block}/${e}`);
        if (additive) {
          const set = new Set(this.selection);
          for (const ref of refs) set.has(ref) ? set.delete(ref) : set.add(ref);
          this.selection = [...set];
        } else {
          this.selection = refs;
        }
        this.applySelection();
        this.emit('napkin-select', { ids: this.getSelection() });
      },
      param: (name, value) => this.emit('napkin-param', { block, name, value }),
      probe: (element, x) => this.emit('napkin-probe', { block, element, x }),
    };
  }

  private applySelection(): void {
    for (const [id, entry] of this.entries) {
      if (!entry.renderer) continue;
      const mine = this.selection.filter((ref) => ref.startsWith(`${id}/`)).map((ref) => ref.slice(id.length + 1));
      entry.renderer.setSelected(new Set(mine));
      const info = (entry.item as BlockItem).info ?? {};
      renderInfo(entry.info!, mine.filter((e) => info[e]).map((e) => info[e]));
    }
  }

  private drop(entry: Entry): void {
    entry.renderer?.destroy();
    entry.section.remove();
  }

  private showEmpty(): void {
    if (this.empty || !this.isConnected) return;
    this.empty = document.createElement('div');
    this.empty.className = 'nk-empty';
    this.empty.textContent = this.getAttribute('empty-text') ?? 'Nothing here yet.';
    this.append(this.empty);
  }

  private emit(type: string, detail: unknown): void {
    this.dispatchEvent(new CustomEvent(type, { detail, bubbles: true }));
  }
}
