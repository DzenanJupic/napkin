// The viewer: a PWA shell around <napkin-view>, paired to a server session by
// the token in the URL fragment (docs/protocol.md).

import 'katex/dist/katex.css';
import '@napkin/renderer/src/styles.css';
import '@napkin/renderer';
import type { NapkinView } from '@napkin/renderer';
import './viewer.css';
import { Connection } from './connection';

const board = document.getElementById('board') as NapkinView;
const status = document.getElementById('status')!;
const selection = document.getElementById('selection')!;
const form = document.getElementById('ask') as HTMLFormElement;
const question = document.getElementById('question') as HTMLInputElement;
const note = document.getElementById('note')!;

const TOKEN_KEY = 'napkin-token';

function token(): string | null {
  const fromHash = location.hash.slice(1);
  if (fromHash) {
    try {
      localStorage.setItem(TOKEN_KEY, fromHash); // the installed PWA starts without a hash
    } catch {
      /* private mode */
    }
    return fromHash;
  }
  try {
    return localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

function showSelection(ids: string[]): void {
  selection.textContent = ids.length ? `Selected: ${ids.join(', ')}` : 'Tap something to select it.';
}

const session = token();
if (!session) {
  status.dataset.state = 'error';
  status.textContent = 'no session';
  board.setAttribute('empty-text', 'Open the link your agent gave you; it ends with #… .');
} else {
  const connection = new Connection(session, {
    message(msg) {
      switch (msg.t) {
        case 'board':
          board.load(msg);
          showSelection(board.getSelection());
          break;
        case 'upsert':
          board.upsert(msg.item, msg.index);
          break;
        case 'remove':
          board.removeItem(msg.id);
          showSelection(board.getSelection());
          break;
        case 'select':
          board.setSelection(msg.ids);
          showSelection(msg.ids);
          break;
      }
    },
    state(state) {
      status.dataset.state = state;
      status.textContent = { open: 'connected', connecting: 'connecting…', closed: 'reconnecting…', refused: 'unknown session' }[state];
    },
  });

  board.addEventListener('napkin-select', (e) => {
    const { ids } = (e as CustomEvent<{ ids: string[] }>).detail;
    showSelection(ids);
    connection.send({ t: 'select', ids });
  });
  for (const type of ['param', 'probe', 'rendered'] as const) {
    board.addEventListener(`napkin-${type}`, (e) => connection.send({ t: type, ...(e as CustomEvent).detail }));
  }
  form.addEventListener('submit', (e) => {
    e.preventDefault();
    const text = question.value.trim();
    if (!text) return;
    connection.send({ t: 'ask', text });
    question.value = '';
    note.hidden = false;
    note.textContent = 'Sent. Your agent reads it the next time it checks the board.';
    window.setTimeout(() => (note.hidden = true), 6000);
  });
}

// Pairing: the link as a QR code, for a phone or tablet beside the computer.
const pairOpen = document.getElementById('pair-open') as HTMLButtonElement;
const pair = document.getElementById('pair') as HTMLDialogElement;
const pairUrl = document.getElementById('pair-url') as HTMLInputElement;
const pairNote = document.getElementById('pair-note')!;
if (session && matchMedia('(hover: hover)').matches) pairOpen.hidden = false; // desktops pair, phones get paired
pairOpen.addEventListener('click', async () => {
  const response = await fetch(`api/pair?s=${encodeURIComponent(session ?? '')}`).catch(() => null);
  if (!response?.ok) return;
  const info: { url: string; qr: string; note: string | null } = await response.json();
  document.getElementById('pair-qr')!.innerHTML = info.qr;
  pairUrl.value = info.url;
  pairNote.hidden = !info.note;
  pairNote.textContent = info.note ?? '';
  pair.showModal();
});
document.getElementById('pair-copy')!.addEventListener('click', () => {
  pairUrl.select();
  navigator.clipboard?.writeText(pairUrl.value).catch(() => undefined); // else it stays selected
});

if ('serviceWorker' in navigator && (location.protocol === 'https:' || location.hostname === 'localhost')) {
  navigator.serviceWorker.register('./sw.js').catch(() => undefined);
}
