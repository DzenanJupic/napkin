// The MCP App adapter: <napkin-view> inside a chat host's sandboxed iframe
// (MCP Apps, protocol 2026-01-26). The host sends the tool result; napkin puts
// the blocks to show in its `_meta`. What the user does goes back three ways:
// the selection into the model's context (ui/update-model-context), questions
// as chat messages (ui/message), and every event to the napkin server through
// an app-only tool, so the side window and napkin_state see it too.

import type { NapkinView } from './view';
import type { Board, BlockItem } from './types';

const PROTOCOL = '2026-01-26';
const META = 'napkin/view';

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Json = any;

interface Pending {
  resolve(value: Json): void;
  reject(error: Error): void;
}

export interface McpAppOptions {
  /** Where to put the selection line, the question box and the link. */
  bar?: HTMLElement;
}

export class McpApp {
  private nextId = 1;
  private pending = new Map<number, Pending>();
  private capabilities: Json = {};
  private url: string | null = null;
  private items = new Map<string, BlockItem>();
  private readonly selectionLine: HTMLElement;
  private readonly askForm: HTMLFormElement;
  private readonly openLink: HTMLButtonElement;

  constructor(private view: NapkinView, options: McpAppOptions = {}) {
    const bar = options.bar ?? document.body.appendChild(document.createElement('div'));
    bar.classList.add('nk-app-bar');
    bar.innerHTML =
      '<div class="nk-app-selection"></div>' +
      '<form class="nk-app-ask" autocomplete="off"><input name="q" placeholder="Ask about the selection…" enterkeyhint="send">' +
      '<button type="submit">Ask</button><button type="button" class="nk-app-open" hidden>Open board ↗</button></form>';
    this.selectionLine = bar.querySelector('.nk-app-selection')!;
    this.askForm = bar.querySelector('.nk-app-ask')!;
    this.openLink = bar.querySelector('.nk-app-open')!;
    window.addEventListener('message', (e) => this.receive(e));
    this.wire();
  }

  async start(): Promise<void> {
    const result = await this.request('ui/initialize', {
      appInfo: { name: 'napkin', version: '0.1.0' },
      appCapabilities: { availableDisplayModes: ['inline', 'fullscreen'] },
      protocolVersion: PROTOCOL,
    });
    this.capabilities = result?.hostCapabilities ?? {};
    this.notify('ui/notifications/initialized', {});
    new ResizeObserver(() => this.reportSize()).observe(document.documentElement);
    this.reportSize();
  }

  // -- JSON-RPC over postMessage ------------------------------------------------

  private post(message: Json): void {
    window.parent.postMessage({ jsonrpc: '2.0', ...message }, '*');
  }

  request(method: string, params: Json): Promise<Json> {
    const id = this.nextId++;
    this.post({ id, method, params });
    return new Promise((resolve, reject) => this.pending.set(id, { resolve, reject }));
  }

  notify(method: string, params: Json): void {
    this.post({ method, params });
  }

  private receive(event: MessageEvent): void {
    if (event.source !== window.parent) return;
    const msg = event.data;
    if (!msg || msg.jsonrpc !== '2.0') return;
    if (msg.method === undefined) {
      const pending = this.pending.get(msg.id);
      if (!pending) return;
      this.pending.delete(msg.id);
      if (msg.error) pending.reject(new Error(msg.error.message ?? 'host error'));
      else pending.resolve(msg.result);
      return;
    }
    const isRequest = msg.id !== undefined;
    switch (msg.method) {
      case 'ui/notifications/tool-result':
        void this.showResult(msg.params);
        break;
      case 'ui/notifications/tool-input':
        if (!this.items.size) this.view.setAttribute('empty-text', 'Drawing…');
        break;
      case 'ui/notifications/tool-cancelled':
        if (!this.items.size) this.showText('Cancelled.');
        break;
      case 'ui/resource-teardown':
        break;
      default:
        if (isRequest) this.post({ id: msg.id, error: { code: -32601, message: `unknown method ${msg.method}` } });
        return;
    }
    if (isRequest) this.post({ id: msg.id, result: {} });
  }

  private reportSize(): void {
    const height = Math.ceil(document.documentElement.getBoundingClientRect().height);
    this.notify('ui/notifications/size-changed', { height });
  }

  // -- the tool result ------------------------------------------------------------

  private async showResult(result: Json): Promise<void> {
    let board: (Board & { url?: string | null }) | undefined = result?._meta?.[META]?.board;
    const ids: string[] | undefined = result?._meta?.[META]?.ids;
    if (!board && ids && this.capabilities.serverTools) {
      const fetched = await this.callTool('napkin_view', { ids }).catch(() => null);
      board = fetched?.structuredContent?.board;
    }
    if (!board) {
      const text = (result?.content ?? []).map((c: Json) => c.text ?? '').join('\n');
      this.showText(text || 'Nothing to show.');
      return;
    }
    this.items.clear();
    for (const item of board.items) if (item.kind !== 'prose') this.items.set(item.id, item as BlockItem);
    this.view.load(board);
    this.url = board.url ?? null;
    this.openLink.hidden = !(this.url && this.capabilities.openLinks);
    this.showSelection(board.selection ?? []);
  }

  private showText(text: string): void {
    this.view.load({ items: [] });
    this.view.querySelector('.nk-empty')?.replaceChildren(text);
  }

  // -- the user's actions ------------------------------------------------------------

  private wire(): void {
    this.view.addEventListener('napkin-select', (e) => {
      const { ids } = (e as CustomEvent<{ ids: string[] }>).detail;
      this.showSelection(ids);
      this.event({ t: 'select', ids });
      if (this.capabilities.updateModelContext) {
        const text = ids.length ? `The user selected in the napkin figure: ${this.describe(ids)}` : 'The user cleared the napkin selection.';
        this.request('ui/update-model-context', { content: [{ type: 'text', text }] }).catch(() => undefined);
      }
    });
    for (const type of ['param', 'probe'] as const) {
      this.view.addEventListener(`napkin-${type}`, (e) => this.event({ t: type, ...(e as CustomEvent).detail }));
    }
    this.askForm.addEventListener('submit', (e) => {
      e.preventDefault();
      const input = this.askForm.elements.namedItem('q') as HTMLInputElement;
      const question = input.value.trim();
      if (!question) return;
      const selection = this.view.getSelection();
      const text = selection.length ? `${question}\n(selected in napkin: ${this.describe(selection)})` : question;
      this.request('ui/message', { role: 'user', content: [{ type: 'text', text }] })
        .then(() => (input.value = ''))
        .catch(() => undefined);
    });
    this.openLink.addEventListener('click', () => {
      if (this.url) this.request('ui/open-link', { url: this.url }).catch(() => undefined);
    });
  }

  /** `esp/GPIO9: strapping pin …; esp/GPIO8: …`, like napkin_state. */
  describe(ids: string[]): string {
    return ids
      .map((ref) => {
        const [block, element] = [ref.slice(0, ref.indexOf('/')), ref.slice(ref.indexOf('/') + 1)];
        const summary = this.items.get(block)?.info?.[element]?.summary;
        return summary ? `${ref}: ${summary}` : ref;
      })
      .join('; ');
  }

  private showSelection(ids: string[]): void {
    this.selectionLine.textContent = ids.length ? `Selected: ${ids.join(', ')}` : 'Tap something to select it.';
  }

  private event(event: Json): void {
    if (this.capabilities.serverTools) this.callTool('napkin_view_event', { event }).catch(() => undefined);
  }

  private callTool(name: string, args: Json): Promise<Json> {
    return this.request('tools/call', { name, arguments: args });
  }
}

/** Start the adapter on a page that holds one <napkin-view>. */
export function startMcpApp(view: NapkinView, options?: McpAppOptions): McpApp {
  const app = new McpApp(view, options);
  void app.start();
  return app;
}
