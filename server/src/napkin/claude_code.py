"""Claude Code adapters around the plain MCP server.

- Channel (research preview): a question typed in the viewer arrives in the
  Claude Code session as a `<channel source="napkin">` message, so the agent
  answers right away instead of the next time it calls napkin_state. Clients
  that don't load napkin as a channel ignore the notification; the question
  still reaches napkin_state.
- Prompt hook: the plugin's UserPromptSubmit hook calls
  `napkin_state(hook=true)`, which attaches the selection to the user's next
  message when it changed.
"""

from __future__ import annotations

import json

import mcp_types as types
from mcp.server.mcpserver import MCPServer
from mcp.server.stdio import stdio_server
from mcp.shared.message import SessionMessage

from .session import Session

CAPABILITY = "claude/channel"
NOTIFICATION = "notifications/claude/channel"
CHANNEL_INSTRUCTIONS = ("\n\nQuestions the user types in the napkin viewer may arrive as "
                        "<channel source=\"napkin\"> messages, with the selection attached; "
                        "answer them in the chat.")


def prompt_context(state: str) -> str:
    """Hook output that adds `state` to the prompt; "" adds nothing.

    Claude Code records an MCP tool hook's plain text but only passes JSON
    `additionalContext` on to the model."""
    if not state:
        return ""
    return json.dumps({"hookSpecificOutput": {
        "hookEventName": "UserPromptSubmit",
        "additionalContext": f"napkin viewer, as the user sent this message:\n{state}"}})


async def run_stdio(mcp: MCPServer, session: Session) -> None:
    """Serve MCP on stdio as a channel: viewer questions become notifications."""
    async with stdio_server() as (read, write):

        async def push(text: str) -> None:
            note = types.JSONRPCNotification(jsonrpc="2.0", method=NOTIFICATION,
                                             params={"content": text})
            await write.send(SessionMessage(note))

        session.on_ask = push
        # The SDK has no public way to advertise an experimental capability.
        server = mcp._lowlevel_server
        await server.run(read, write, server.create_initialization_options(
            experimental_capabilities={CAPABILITY: {}}))
