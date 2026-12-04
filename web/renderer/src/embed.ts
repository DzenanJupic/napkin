// The embed adapter: <napkin-view> in a native app's WebView or an iframe,
// working offline. The host speaks the viewer protocol (docs/protocol.md) in
// place of a server: it hands in server messages (a board compiled ahead of
// time with `napkin compile`, or messages it relays from a server) and gets
// the viewer's messages back, after one `{"t": "ready"}`. While a host is
// listening, `{"t": "size", "h": <CSS px>}` follows the page's height, so a
// host can show the board inline at its full height instead of scrolling it.
//
// Out, to the first channel that exists (JSON text, or an object for a frame):
//   Android  window.NapkinHost.postMessage(json)   addJavascriptInterface or addWebMessageListener
//   iOS      webkit.messageHandlers.napkin.postMessage(json)
//   a frame  parent.postMessage({napkin: msg}, '*')
// In:
//   window.napkin.receive(msg)    a server message, as an object or JSON text (evaluateJavascript)
//   a message event              {napkin: msg} from the parent frame, or NapkinHost's reply
//   window.napkin.snapshot()     the board as shown, to save and `receive` later as a board
// Page options, in the query string: `bg` the background around the cards (a
// CSS colour, e.g. `transparent` on a dark app), `pad` the margin around them.

import { apply, forward, type ServerMessage, type ViewerMessage } from './protocol';
import type { Board } from './types';
import type { NapkinView } from './view';

export type HostMessage = ViewerMessage | { t: 'ready' } | { t: 'size'; h: number };

export interface Embed {
  receive(msg: ServerMessage | string): void;
  snapshot(): Board;
}

interface NativeHost {
  postMessage(json: string): void;
  addEventListener?(type: 'message', listener: (e: MessageEvent) => void): void;
}

interface HostWindow {
  NapkinHost?: NativeHost;
  webkit?: { messageHandlers?: { napkin?: { postMessage(json: string): void } } };
  napkin?: Embed;
}

/** How to reach the host, or null on a page of its own. */
export function hostSender(win: Window = window): ((msg: HostMessage) => void) | null {
  const w = win as Window & HostWindow;
  const android = w.NapkinHost;
  if (typeof android?.postMessage === 'function') return (msg) => android.postMessage(JSON.stringify(msg));
  const ios = w.webkit?.messageHandlers?.napkin;
  if (ios) return (msg) => ios.postMessage(JSON.stringify(msg));
  if (win.parent !== win) return (msg) => win.parent.postMessage({ napkin: msg }, '*');
  return null;
}

/** The page's own look from its query string: `bg` around the cards, `pad` around them. */
export function applyPageOptions(search: string, doc: Document = document): void {
  const options = new URLSearchParams(search);
  const bg = options.get('bg');
  if (bg !== null) for (const el of [doc.documentElement, doc.body]) el.style.background = bg;
  const pad = options.get('pad');
  if (pad !== null) doc.body.style.padding = pad;
}

/** Tell the host the page's height whenever it changes (where the browser can observe it). */
function reportSize(send: (msg: HostMessage) => void): void {
  if (typeof ResizeObserver === 'undefined') return;
  let last = -1;
  new ResizeObserver(() => {
    const h = Math.ceil(document.documentElement.getBoundingClientRect().height);
    if (h !== last) send({ t: 'size', h: (last = h) });
  }).observe(document.documentElement);
}

/** Start the adapter on a page that holds one <napkin-view>, optionally with a board to show. */
export function startEmbed(view: NapkinView, board?: Board): Embed {
  const w = window as Window & HostWindow;
  applyPageOptions(location.search);
  const embed: Embed = {
    receive: (msg) => apply(view, typeof msg === 'string' ? JSON.parse(msg) : msg),
    snapshot: () => view.snapshot(),
  };
  w.napkin = embed;
  window.addEventListener('message', (e) => {
    if (e.source === window.parent && window.parent !== window && e.data?.napkin) embed.receive(e.data.napkin);
  });
  const native = w.NapkinHost;
  if (typeof native?.addEventListener === 'function') {
    native.addEventListener('message', (e) => embed.receive(e.data));
  }
  const send = hostSender();
  if (send) {
    forward(view, send, { describe: true });
    send({ t: 'ready' });
    reportSize(send);
  }
  if (board) view.load(board);
  return embed;
}
