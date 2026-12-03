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
