"""Workaround for microsoft/agent-framework #5941.

AG-UI clients (Dojo / CopilotKit) replay conversation history on each turn but
drop or mis-pair the tool result messages from prior turns. This breaks both
Chat Completions and Responses API on subsequent turns.

This module wraps AgentFrameworkAgent and repairs the inbound messages list
before handing it to the library by injecting synthetic ToolMessage entries
for any orphan AssistantMessage.tool_calls.

Remove once the upstream fix lands.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import AsyncGenerator
from typing import Any

from ag_ui.core import BaseEvent
from agent_framework_ag_ui import AgentFrameworkAgent

logger = logging.getLogger(__name__)

_SYNTHETIC_CONTENT = "[tool result was not preserved in client history; synthesized by server workaround]"

# Repair is limited to declaration-only display tools. Server-side tool
# calls (search_*, confirm_reservation, …) and the synthetic confirm_changes
# tool are handled correctly by agent_framework_ag_ui's own
# _sanitize_tool_history; injecting here would conflict with it.
_REPAIRABLE_TOOL_NAMES = {"present_trip_plan", "render_booking_form"}


def _tool_calls_of(msg: dict[str, Any]) -> list[dict[str, Any]]:
    """AG-UI wire format uses camelCase; tolerate both."""
    return msg.get("toolCalls") or msg.get("tool_calls") or []


def _tool_call_id_of(msg: dict[str, Any]) -> str | None:
    return msg.get("toolCallId") or msg.get("tool_call_id")


def _repair_messages(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Insert synthetic tool messages for any orphan assistant.tool_calls.

    AG-UI spec puts a tool's result in a separate ToolMessage that follows
    the AssistantMessage carrying the tool_call. Clients sometimes drop these
    on replay, leaving the LLM with an `assistant{tool_calls}` that has no
    matching `tool{tool_call_id}`. OpenAI rejects this with HTTP 400.

    We scan messages in order; whenever we hit an assistant message with
    tool_calls, we ensure every referenced tool_call_id has a matching tool
    message somewhere later in the list before the next assistant message.
    Missing ones are inserted with placeholder content right after the
    assistant message.
    """
    repaired: list[dict[str, Any]] = []
    injected = 0
    for i, msg in enumerate(messages):
        repaired.append(msg)
        if msg.get("role") != "assistant":
            continue
        tool_calls = _tool_calls_of(msg)
        if not tool_calls:
            continue

        # Collect all tool_call_ids that already have a matching tool message
        # somewhere in the rest of the list (lookahead to end of array).
        present_ids: set[str] = set()
        for later in messages[i + 1 :]:
            if later.get("role") == "tool":
                tcid = _tool_call_id_of(later)
                if tcid:
                    present_ids.add(tcid)

        for tc in tool_calls:
            tcid = tc.get("id")
            name = (tc.get("function") or {}).get("name", "")
            if not tcid or tcid in present_ids:
                continue
            if name not in _REPAIRABLE_TOOL_NAMES:
                # backend tools / confirm_changes are handled server-side
                continue
            synthetic = {
                "id": f"synthetic-{uuid.uuid4().hex[:12]}",
                "role": "tool",
                "toolCallId": tcid,
                "content": _SYNTHETIC_CONTENT,
            }
            repaired.append(synthetic)
            injected += 1

    if injected:
        logger.warning(
            "agent_repair: injected %d synthetic tool message(s) to preserve "
            "tool_call/tool_result pairing across AG-UI replays",
            injected,
        )
    return repaired


class RepairingAgentFrameworkAgent(AgentFrameworkAgent):
    """AgentFrameworkAgent subclass that repairs orphan tool_calls before run."""

    async def run(  # type: ignore[override]
        self,
        input_data: dict[str, Any],
    ) -> AsyncGenerator[BaseEvent, None]:
        # Re-enable repair: declaration-only tools (func=None) never produce a
        # TOOL_CALL_RESULT, and some LLMs split text + tool_calls across
        # consecutive assistant messages, which makes server-side
        # _sanitize_tool_history lose the pending state. Force-inject a
        # synthetic tool message right after any assistant.toolCalls that has
        # no matching tool result later in the list.
        messages = input_data.get("messages")
        if isinstance(messages, list):
            input_data = {**input_data, "messages": _repair_messages(messages)}
        async for event in super().run(input_data):
            yield event
