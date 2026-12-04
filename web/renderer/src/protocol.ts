// The viewer protocol (docs/protocol.md) on a <napkin-view>, whatever carries
// it: the viewer's WebSocket, or a native app that relays a server or replays
// a board compiled ahead of time (the embed page).

import type { Board, Item } from './types';
import type { NapkinView } from './view';

/** What the server (or a host standing in for it) sends. */
export type ServerMessage =
  | ({ t: 'board' } & Board)
  | { t: 'upsert'; item: Item; index?: number }
  | { t: 'remove'; id: string }
  | { t: 'select'; ids: string[] };

/** What the viewer sends back. A selection carries its description as
 * napkin_state words it, for hosts that pass it to the agent themselves. */
export type ViewerMessage =
  | { t: 'select'; ids: string[]; text?: string }
  | { t: 'param'; block: string; name: string; value: number }
  | { t: 'probe'; block: string; element: string; x: number }
  | { t: 'rendered'; id: string; rev: number; error: string | null }
  | { t: 'ask'; text: string };

/** Apply one server message to the view. Unknown types are ignored. */
export function apply(view: NapkinView, msg: ServerMessage): void {
  switch (msg.t) {
    case 'board':
      view.load(msg);
      break;
    case 'upsert':
      view.upsert(msg.item, msg.index);
      break;
    case 'remove':
      view.removeItem(msg.id);
      break;
    case 'select':
      view.setSelection(msg.ids);
      break;
  }
}

/** Send what the user does in the view as viewer messages. */
export function forward(view: NapkinView, send: (msg: ViewerMessage) => void, options: { describe?: boolean } = {}): void {
  view.addEventListener('napkin-select', (e) => {
    const { ids } = (e as CustomEvent<{ ids: string[] }>).detail;
    send(options.describe ? { t: 'select', ids, text: view.describe(ids) } : { t: 'select', ids });
  });
  for (const type of ['param', 'probe', 'rendered'] as const) {
    view.addEventListener(`napkin-${type}`, (e) => send({ t: type, ...(e as CustomEvent).detail }));
  }
}
