# Roadmap

**Current phase: 5, Embedding and release.**

## Phase 0: Spikes. Done: see the 2026-12-02 entries in [docs/decisions.md](docs/decisions.md).

## Phase 1: The loop, with four components. Done: `math`, `plot`, `circuit`, `pinout`, verified with a real Claude Code session.

## Phase 2: Documents and exports. Done: documents, themes, exports; acceptance in [examples/trigonometrie.md](examples/trigonometrie.md).

## Phase 3: Every host. Done: remote server with OAuth, MCP App, plugin, pairing, bridge, Docker; see [docs/hosts.md](docs/hosts.md).

## Phase 4: Coverage. Done: a component for every figure type of an EE script, up to `smith`, DIP pinouts and `pcb` (KiCad boards); see the 2026-12-03 entries in [docs/decisions.md](docs/decisions.md).

## Phase 5: Embedding and release

Embedding is done: apps ship one offline page and feed it compiled boards
([docs/hosts.md](docs/hosts.md#an-app-offline-the-embed-page)).

- [ ] Make the repository public. Distribution is GitHub only: a clone for
      the plugin and local use, the Dockerfile for the remote server, and
      the embed page from the web build. No PyPI or npm packages.

## Open decisions (not covered by a spike yet)

- Theme fonts (sans-serif figures), once a course needs them.
