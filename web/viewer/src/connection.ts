// The viewer's WebSocket, reconnecting with backoff. The server answers every
// (re)connect with a full board snapshot, so nothing needs replaying.

export type ConnectionState = 'connecting' | 'open' | 'closed' | 'refused';

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type Message = any;

interface Handlers {
  message(msg: Message): void;
  state(state: ConnectionState): void;
}

const MAX_DELAY = 10_000;

export class Connection {
  private ws: WebSocket | null = null;
  private delay = 500;
  private queue: string[] = [];

  constructor(private token: string, private handlers: Handlers) {
    this.connect();
  }

  send(message: Message): void {
    const text = JSON.stringify(message);
    if (this.ws?.readyState === WebSocket.OPEN) this.ws.send(text);
    else this.queue.push(text);
  }

  private connect(): void {
    const proto = location.protocol === 'https:' ? 'wss:' : 'ws:';
    const ws = new WebSocket(`${proto}//${location.host}/ws?s=${encodeURIComponent(this.token)}`);
    this.ws = ws;
    this.handlers.state('connecting');
    ws.onopen = () => {
      this.delay = 500;
      this.handlers.state('open');
      for (const text of this.queue.splice(0)) ws.send(text);
    };
    ws.onmessage = (e) => {
      try {
        this.handlers.message(JSON.parse(e.data));
      } catch (err) {
        console.error('napkin: bad message', err);
      }
    };
    ws.onclose = (e) => {
      if (e.code === 4404) {
        this.handlers.state('refused');
        return;
      }
      this.handlers.state('closed');
      window.setTimeout(() => this.connect(), this.delay);
      this.delay = Math.min(this.delay * 2, MAX_DELAY);
    };
  }
}
