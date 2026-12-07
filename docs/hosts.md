# Hosts

One core, plain MCP. Everything host-specific is an adapter around it: the
Claude Code plugin (hook, skill, channel), the MCP App for claude.ai, and
pairing. A client that knows none of them still gets all five tools.

## Claude Code on your machine: the plugin

```
/plugin marketplace add DzenanJupic/napkin
/plugin install napkin@napkin
```

The plugin starts `napkin serve` (MCP on stdio, viewer on
`localhost:8765`). napkin is distributed through GitHub only, so set its
`checkout` option to a clone of this repo with the viewer built (`cd web &&
npm ci && npm run build`). It needs uv and TeX Live (see the README).

- **Prompt hook:** before each message, `napkin_state(hook=true)` runs.
  When the selection changed, it rides along with the message as
  `additionalContext`, so "what's this pin for?" needs no extra tool call.
- **Skill:** when to draw, and how to read what the user points at.
- **Channel** (research preview): questions typed in the viewer arrive in
  the session as `<channel>` messages. Third-party channels are not on the
  preview allowlist yet, so start Claude Code with
  `claude --dangerously-load-development-channels plugin:napkin@napkin`.
  Without it, those questions wait for the next `napkin_state`.

**Pairing a phone or tablet:** turn on the plugin's *Phones and tablets*
option, or start the server on all interfaces with
`napkin serve --host 0.0.0.0`. Then use the viewer's *Pair device* button,
or run `napkin pair` in a terminal, to get the board link as a QR code. The token in the link is what lets a device see and drive the board.

Any other stdio MCP client: `uv run --project server napkin serve`.

## Remote: `napkin serve --http`

One server for many conversations: MCP over streamable HTTP at `/mcp`, the
viewer at `/`. Run it behind a reverse proxy that terminates TLS:

```bash
docker build -t napkin .
docker run -d -p 8765:8765 -v napkin:/data -e NAPKIN_PUBLIC_URL=https://napkin.example.org napkin
```

Without Docker: `uv run napkin serve --http --public-url https://…` in
`server/`. The first start prints the **access key** once and stores it in
the state directory. `NAPKIN_KEY` sets the key instead. `--open` drops the
key, but only on a loopback address.

**Boards:** `?board=<name>` on the MCP URL picks a board (default `main`).
Every connection to a board draws on it, and its viewers watch it. A
board's viewer link is derived from the server secret, so a paired device
stays paired across restarts. Boards are saved and restored.

### claude.ai and the Claude apps

Add a custom connector with the URL `https://…/mcp`. The connector signs
in through napkin's OAuth login page, which asks for the access key once.
Blocks render inline in the chat (MCP App). A click there reaches the
model as context, and *Ask* sends a message with the selection attached.
*Open board ↗* opens the same board in the viewer, for a second screen.

### Clients that send headers

```bash
claude mcp add --transport http napkin "https://…/mcp?board=lab" --header "Authorization: Bearer $NAPKIN_KEY"
```

### A bridge: headless Claude Code behind an app

A server process answers a mobile app by running Claude Code headless, and
the app shows the board next to its chat:

1. `GET /api/board?name=phone` with `Authorization: Bearer <key>` returns
   `{"board": "phone", "url": "…/#<token>"}`. The app loads that URL in a
   WebView.
2. The bridge runs `claude -p` with napkin as an HTTP server:

   ```bash
   claude -p --input-format stream-json --output-format stream-json --verbose \
     --mcp-config '{"mcpServers": {"napkin": {"type": "http",
       "url": "https://…/mcp?board=phone",
       "headers": {"Authorization": "Bearer <key>"}}}}' \
     --strict-mcp-config --allowedTools mcp__napkin
   ```
3. Taps in the WebView reach the agent through `napkin_state`.

Or the app shows the blocks in its chat, as an MCP App would:

1. Add `&inline=1` to the MCP URL: results then carry no viewer link for
   the agent to pass on.
2. When a `napkin_show` or `napkin_update` result arrives in the stream
   (`shown: a, b` / `updated: a`), the bridge fetches those blocks,
   compiled, with `GET /api/board?name=phone&view=1&ids=a,b`, and hands
   the JSON to the app, which shows it with the embed page (below).
3. A selection in the app goes along with the user's next message, as the
   Claude Code prompt hook does.

### An app, offline: the embed page

The app ships `napkin-embed.html` (one file, 1.9 MB: renderer, styles and
fonts) and feeds it compiled boards; see
[protocol.md](protocol.md#in-an-app-the-embed-page). Boards stay
interactive (clicks, info, plot sliders) without a network.

- **Saving:** a board as JSON (`napkin_export` with `format: json`, then
  fetch the URL), or whatever the page shows (`napkin.snapshot()`).
- **Online:** relay the board's WebSocket (`/ws?s=<token>`, the token from
  `/api/board`) between the server and the page, so taps reach
  `napkin_state` as from any viewer.
- **Context:** a selection arrives with its text, so the app can attach it
  to the user's next message, as the Claude Code prompt hook does.

On Android:

```kotlin
webView.settings.javaScriptEnabled = true
webView.addJavascriptInterface(object {
    @JavascriptInterface  // runs on a background thread
    fun postMessage(json: String) {
        // {"t":"ready"}: hand in a board; {"t":"select","ids":[…],"text":"…"}: context
    }
}, "NapkinHost")
webView.setBackgroundColor(Color.TRANSPARENT)
webView.loadUrl("file:///android_asset/napkin/napkin-embed.html?bg=transparent&pad=0")
// {"t":"size","h":…}: the board's height in dp, to size the WebView inline
// after "ready", on the main thread; the board is JSON text:
webView.evaluateJavascript("napkin.receive(${JSONObject.quote(board)})", null)
```

### HTTP endpoints

| Path | Auth | Does |
|---|---|---|
| `/mcp` | key or OAuth token | MCP (streamable HTTP) |
| `/authorize` `/token` `/register` `/revoke` `/login` `/.well-known/…` | | OAuth 2.1 with dynamic client registration and PKCE |
| `/api/board?name=` | key or OAuth token | a board's viewer link; with `view=1` (`&ids=a,b`) its compiled blocks |
| `/ws?s=<token>` | board token | the viewer protocol ([protocol.md](protocol.md)) |
| `/api/pair?s=<token>` | board token | the board link and its QR code (SVG) |
| `/files/<token>/…` | board token | exports |
| `/fonts/<hash>.woff2` | | KaTeX fonts for the inline view |
| `/healthz` | | liveness |
