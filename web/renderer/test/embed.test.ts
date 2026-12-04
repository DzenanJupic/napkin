import { afterEach, describe, expect, it } from 'vitest';
import '../src/index';
import { applyPageOptions, hostSender, startEmbed, type HostMessage } from '../src/embed';
import type { BlockItem } from '../src/types';
import type { NapkinView } from '../src/view';

const SVG = `<svg width='100pt' height='50pt' viewBox='0 0 100 50'>
  <g data-napkin-id='R1'><path d='M0 0L10 0'/></g></svg>`;

const block = (id: string): BlockItem => ({
  id, kind: 'circuit', rev: 1, svg: SVG, info: { R1: { title: 'R1', summary: 'resistor, 1 kΩ' } },
});

type Hosted = Window & { NapkinHost?: unknown; napkin?: unknown };

function app(): { view: NapkinView; sent: HostMessage[] } {
  const sent: HostMessage[] = [];
  (window as Hosted).NapkinHost = { postMessage: (json: string) => sent.push(JSON.parse(json)) };
  document.body.innerHTML = '<napkin-view></napkin-view>';
  return { view: document.querySelector('napkin-view') as NapkinView, sent };
}

afterEach(() => {
  delete (window as Hosted).NapkinHost;
  delete (window as Hosted).napkin;
});

describe('hostSender', () => {
  it('finds Android, then iOS, else nothing on a page of its own', () => {
    const android: string[] = [];
    const ios: string[] = [];
    const page = { parent: null } as unknown as Window;
    (page as unknown as { parent: Window }).parent = page;
    expect(hostSender(page)).toBeNull();
    const both = Object.assign(page, {
      NapkinHost: { postMessage: (json: string) => android.push(json) },
      webkit: { messageHandlers: { napkin: { postMessage: (json: string) => ios.push(json) } } },
    });
    hostSender(both)!({ t: 'ready' });
    expect(android).toEqual(['{"t":"ready"}']);
    delete (both as Hosted).NapkinHost;
    hostSender(both)!({ t: 'ready' });
    expect(ios).toEqual(['{"t":"ready"}']);
  });
});

describe('startEmbed', () => {
  it('says ready, then takes server messages as objects or JSON text', () => {
    const { view, sent } = app();
    const embed = startEmbed(view);
    expect(sent).toEqual([{ t: 'ready' }]);
    embed.receive(JSON.stringify({ t: 'board', items: [block('a')] }));
    embed.receive({ t: 'upsert', item: block('b'), index: 0 });
    expect(embed.snapshot().items.map((i) => i.id)).toEqual(['b', 'a']);
    embed.receive({ t: 'remove', id: 'b' });
    embed.receive({ t: 'select', ids: ['a/R1'] }); // from another viewer: not sent back
    expect(embed.snapshot()).toMatchObject({ items: [{ id: 'a' }], selection: ['a/R1'] });
    expect(sent.filter((m) => m.t === 'select')).toEqual([]);
    expect(sent.filter((m) => m.t === 'rendered').map((m) => (m as { id: string }).id)).toEqual(['a', 'b']);
  });

  it("reports the user's selection with its description", () => {
    const { view, sent } = app();
    startEmbed(view, { items: [block('rc')] });
    const r1 = view.querySelector('[data-napkin-id="R1"]')!;
    r1.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, button: 0 }));
    r1.dispatchEvent(new PointerEvent('pointerup', { bubbles: true, button: 0 }));
    expect(sent).toContainEqual({ t: 'select', ids: ['rc/R1'], text: 'rc/R1: resistor, 1 kΩ' });
    expect((window as Hosted).napkin).toBeDefined();
  });

  it('works on a page of its own, without a host', () => {
    document.body.innerHTML = '<napkin-view></napkin-view>';
    const view = document.querySelector('napkin-view') as NapkinView;
    const embed = startEmbed(view, { items: [block('x')] });
    expect(embed.snapshot().items.map((i) => i.id)).toEqual(['x']);
  });
});

describe('applyPageOptions', () => {
  it('sets the background around the cards and their margin from the query string', () => {
    applyPageOptions('?bg=transparent&pad=0');
    expect(document.documentElement.style.background).toBe('transparent');
    expect(document.body.style.background).toBe('transparent');
    expect(document.body.style.padding).toBe('0px');
  });

  it('leaves the page alone without options', () => {
    document.body.removeAttribute('style');
    applyPageOptions('');
    expect(document.body.getAttribute('style')).toBeNull();
  });
});
