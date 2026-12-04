// The embed adapter: <napkin-view> in a native app's WebView or an iframe,
// working offline. The host speaks the viewer protocol (docs/protocol.md) in
// place of a server: it hands in server messages (a board compiled ahead of
// time with `napkin compile`, or messages it relays from a server) and gets
// the viewer's messages back, after one `{"t": "ready"}`.
//
// Out, to the first channel that exists (JSON text, or an object for a frame):
//   Android  window.NapkinHost.postMessage(json)   addJavascriptInterface or addWebMessageListener
//   iOS      webkit.messageHandlers.napkin.postMessage(json)
//   a frame  parent.postMessage({napkin: msg}, '*')
// In:
//   window.napkin.receive(msg)    a server message, as an object or JSON text (evaluateJavascript)
//   a message event              {napkin: msg} from the parent frame, or NapkinHost's reply
//   window.napkin.snapshot()     the board as shown, to save and `receive` later as a board

import { apply, forward, type ServerMessage, type ViewerMessage } from './protocol';
import type { Board } from './types';
import type { NapkinView } from './view';

export type HostMessage = ViewerMessage | { t: 'ready' };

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

/** Start the adapter on a page that holds one <napkin-view>, optionally with a board to show. */
export function startEmbed(view: NapkinView, board?: Board): Embed {
  const w = window as Window & HostWindow;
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
  }
  if (board) view.load(board);
  return embed;
}
