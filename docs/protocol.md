# Viewer protocol

The viewer talks to the server over one WebSocket: `ws://host:port/ws?s=<token>`.
Messages are JSON objects with a type field `t`. An unknown token closes the
socket with code 4404.

## Server → viewer

| `t` | Fields | Meaning |
|---|---|---|
| `board` | `items`, `theme`, `selection` | Full state; sent on connect and when a document replaces the board. |
| `upsert` | `item`, `index` | Add or replace one item at `index`. |
| `remove` | `id` | Remove an item. |
| `select` | `ids` | Another viewer changed the selection. |

An item is either prose, `{id, kind: "prose", text}` (Markdown), or a block:

```json
{"id": "rc", "kind": "plot", "rev": 7, "title": "…",
 "svg": "<svg …>",            // server-rendered (circuit, pinout, kmap, timing, …)
 "data": {…},                 // what the browser renders itself (math, plot, bode)
 "info": {"R1": {"title": "R1", "summary": "resistor, 1kΩ, nodes 1–2",
                 "lines": ["…"], "refs": [{"label": "ds", "title": "…", "url": "…"}]}}}
```

Every element a user can point at is a `data-napkin-id` in the SVG or the
browser's own drawing, with an `info` entry keyed by that id.

## Viewer → server

| `t` | Fields | Meaning |
|---|---|---|
| `select` | `ids: ["rc/R1", …]` | The selection is now exactly these elements. |
| `probe` | `block`, `element`, `x` | Clicked a curve at x (SI units). |
| `param` | `block`, `name`, `value` | Moved a slider (SI units). |
| `ask` | `text` | A question typed in the viewer. |
| `rendered` | `id`, `rev`, `error?` | How rendering block `id` at `rev` went. |

The server turns these into `napkin_state` text. Consecutive selections and
moves of the same slider coalesce, so the agent reads one line per gesture.

## In an app: the embed page

`web/renderer/dist/napkin-embed.html` (from `npm run build`) is the
renderer as one self-contained page, made to ship inside an app and work
offline. The app speaks this same protocol in place of the server: it hands
in server messages and gets the viewer messages back. A board compiled
ahead of time is a `board` message: `napkin render doc.md -o doc.json`
(`--figures` leaves the prose out), or `napkin_export` with `format: json`.

| Direction | How |
|---|---|
| page → app, Android | `window.NapkinHost.postMessage(json)`: `addJavascriptInterface` or `addWebMessageListener` |
| page → app, iOS | `webkit.messageHandlers.napkin.postMessage(json)` |
| page → frame parent | `parent.postMessage({napkin: msg}, "*")` |
| app → page | `napkin.receive(msg)`, an object or JSON text (`evaluateJavascript`); in a frame, a `{napkin: msg}` message; with `addWebMessageListener`, a reply |
| app ← page, on demand | `napkin.snapshot()`: the board as shown, a `board` message without `t` |

The page sends `{"t": "ready"}` once it can take messages, then
`{"t": "size", "h": 612}` whenever its height changes (CSS px, which are dp
in a WebView), so an app can show the board inline at full height. A
`select` carries `text`, the selection in napkin_state's words
(`esp/GPIO9: strapping pin …`), for an app that passes it to the agent
itself. `ask` is not sent: the app has its own chat input. HTML exports
start the same way, so an exported page in a WebView reports too.

The query string sets the page around the cards: `bg`, a CSS colour
(`?bg=transparent` lets a dark app show through), and `pad`, the margin
(`?pad=0`). The figures stay black on white cards, as in print.
