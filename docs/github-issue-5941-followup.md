# Issue #5941 — Follow-up after further investigation

## TL;DR

After the original report I built an HTML+JS AG-UI client to bypass Dojo entirely, then ran the official Python `AGUIChatClient` against the same Python server. The results isolate the bug **to the AG-UI Dojo (CopilotKit) frontend's history serialization**, not to `agent-framework-ag-ui` itself.

I also worked out the canonical HITL wire format and got all four AG-UI features (Agentic Chat, Human-in-the-Loop, Shared State, Agentic Generative UI) working end-to-end against a Foundry project endpoint with `OpenAIChatCompletionClient`. Sharing both findings here so others searching for the same symptoms can short-circuit the dig.

## 1. Server is fine; the wire-format bug is in Dojo

Two clients, same Python server (`agent_framework_ag_ui==1.0.0rc1`), same Foundry endpoint, same `Agent`:

| Client | Multi-turn tool call | Inbound history of turn 2 |
|---|---|---|
| Python `AGUIChatClient` (CLI) | ✅ Works | `assistant.toolCalls=[{id: "call_...", ...}]`, `tool.toolCallId="call_..."` preserved; only minor `tool_call_id` field naming inconsistency |
| AG-UI Dojo (`apps/dojo`, latest) | ❌ HTTP 400 | `assistant.toolCalls=[]` (id information completely lost), `tool.toolCallId=null`, ordering inverted (`tool` → `assistant` instead of `assistant` → `tool`) |

So the original "Python AG-UI is broken for multi-turn" framing in my opening post was inaccurate. The accurate framing is:

- **`agent_framework_ag_ui` server: correct.**
- **AG-UI Dojo (CopilotKit) frontend: serializes assistant tool_calls as empty arrays on history replay**, making it impossible for any server to reconstruct the missing pairing.

This matches CopilotKit/CopilotKit#3884 and the .NET-side report in #2699, but on the *Python + Microsoft Foundry + Dojo* path that's not currently covered by either.

## 2. HITL canonical wire format (was non-obvious)

The Microsoft Learn docs don't currently describe the on-the-wire shape for HITL approvals. After reading `agent_framework_ag_ui/_run_common.py` and `_message_adapters.py` I worked out the following, which now powers a working approval flow in my client:

**Server → Client.** When an `@tool(approval_mode="always_require")` tool is invoked, `_emit_approval_request` (in `_run_common.py`) emits **two parallel things**:

1. A `CustomEvent` (this is the canonical one):
   ```json
   {
     "type": "CUSTOM",
     "name": "function_approval_request",
     "value": {
       "id": "<approval-content-id>",
       "function_call": { "call_id": "...", "name": "<inner_tool>", "arguments": {...} }
     }
   }
   ```
   The `value.id` here is the `FunctionApprovalRequestContent.id`, which is also what `pending_approvals[f"{thread_id}:{content.id}"]` is keyed on (in `_agent_run.py` line ~920).

2. A synthetic `TOOL_CALL_START/ARGS/END` for a tool named `confirm_changes`, with its own freshly-generated `tool_call_id` (different from the approval id). This is used for UI surfaces that want to show approval as a tool-call card.

**Client → Server.** Approval responses go on the *next turn's user message* via a `function_approvals` array (handled in `_message_adapters.py` line 826-846):
```json
{
  "role": "user",
  "content": "",
  "function_approvals": [{
    "id": "<value.id from the CustomEvent above>",
    "call_id": "<inner tool call_id>",
    "name": "<inner tool name>",
    "arguments": <inner tool args>,
    "approved": true
  }]
}
```

**Common pitfalls I hit before getting this right:**

- Sending `{"accepted": true}` as plain text in the user message: works only if `pending_confirm_changes_id` is still set, which it isn't after `_sanitize_tool_history` filters confirm_changes out of the assistant message (line 50-72 of `_message_adapters.py`). Falls into the "user provided follow-up message" branch (line 145) and the pending tool gets a synthetic "skipped" result, causing the LLM to retry the tool — infinite approval loop in my testing.
- Using the synthetic `confirm_changes` tool_call_id as `function_approvals[].id`: rejected by `_resolve_approval_responses` with `Rejected approval response id=...: no matching pending approval request` because `pending_approvals` is keyed on the `FunctionApprovalRequestContent.id` emitted via `CustomEvent`, not the synthetic confirm_changes id.

Documenting the canonical `CustomEvent("function_approval_request")` path in the [Human-in-the-Loop docs](https://learn.microsoft.com/agent-framework/integrations/ag-ui/human-in-the-loop) would save the next person several hours.

## 3. Suggested doc/UX touch-ups

1. Add a one-liner to the [AG-UI integration page](https://learn.microsoft.com/agent-framework/integrations/ag-ui/) noting the current Dojo multi-turn limitation, and link CopilotKit/CopilotKit#3884.
2. Add the `function_approvals` wire format (and the `CustomEvent("function_approval_request")` server emission) to the HITL doc.
3. Consider tightening the synthetic-tool-result heuristic in `_sanitize_tool_history` so that when the next user message looks like an approval JSON but `pending_confirm_changes_id` is None, the server emits a clearer 4xx instead of silently injecting `"Tool execution skipped - user provided follow-up message"` and looping.

Happy to open separate issues / PRs for any of these if useful.

## 4. Repro repo (sanitized)

If a sanitized repo of the four-feature PoC would help reproduction or doc-writing, let me know — I can share it without the Foundry endpoint and key.
