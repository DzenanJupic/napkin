import { NapkinView } from './view';

export { NapkinView };
export type { Board, BlockItem, Info, Item, ProseItem, Theme } from './types';
export { formatSI } from './units';
export { parse as parseExpr } from './expr';
export { apply, forward } from './protocol';
export type { ServerMessage, ViewerMessage } from './protocol';

if (!customElements.get('napkin-view')) customElements.define('napkin-view', NapkinView);
