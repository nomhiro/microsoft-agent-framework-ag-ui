"""Microsoft Foundry Hosted Agent entrypoint for the Shirokuma Rental PoC.

This module ports the reservation assistant (Microsoft Agent Framework + AG-UI)
onto the Foundry Hosted Agent runtime **without changing the AG-UI wire
protocol**. It uses the low-level ``azure-ai-agentserver-invocations`` adapter
(``InvocationAgentServerHost``), whose custom ``invoke_handler`` gives full
control over the HTTP request/response — exactly what a non-OpenAI, raw-SSE
protocol like AG-UI needs.

The adapter fulfils the hosted-agent runtime contract for us:

* listens on port 8088 (``PORT`` env override), binds ``0.0.0.0``
* serves ``GET /readiness`` health probe
* serves ``POST /invocations`` (dispatched to ``handle_invoke`` below)
* manages the session id (``agent_session_id`` query param + response header)
* graceful ``SIGTERM`` shutdown, OpenTelemetry instrumentation

Our handler simply re-implements the same event pump that
``agent_framework_ag_ui.add_agent_framework_fastapi_endpoint`` runs internally:
parse the AG-UI ``RunAgentInput`` body, drive the reservation agent, and stream
the encoded AG-UI events back as ``text/event-stream``. The HITL wire format
(``function_approval_request`` CustomEvent → ``function_approvals[].id``) and
the Generative UI tool events flow through untouched.

``main.py`` (the original 4-endpoint FastAPI app) is left intact; this is an
additional, parallel entrypoint.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncGenerator

from ag_ui.core import RunErrorEvent
from ag_ui.encoder import EventEncoder
from agent_framework_ag_ui import AGUIRequest
from azure.ai.agentserver.invocations import InvocationAgentServerHost
from starlette.requests import Request
from starlette.responses import Response, StreamingResponse

from .endpoints import reservation
from .llm import build_hosted_chat_client

logger = logging.getLogger("shirokuma_rental.hosted")

# Build the reservation agent once at import time. The keyless chat client is
# resolved from the platform-injected env (FOUNDRY_PROJECT_ENDPOINT +
# DefaultAzureCredential), falling back to the local .env key client.
_runner = reservation.build(client=build_hosted_chat_client())

app = InvocationAgentServerHost()


@app.invoke_handler
async def handle_invoke(request: Request) -> Response:
    """POST /invocations — AG-UI RunAgentInput in, AG-UI SSE stream out."""
    payload = await request.json()
    # AGUIRequest normalizes the AG-UI wire format (camelCase aliases,
    # defaults) exactly like the FastAPI endpoint does.
    request_body = AGUIRequest.model_validate(payload)
    input_data = request_body.model_dump(exclude_none=True)

    session_id = getattr(request.state, "session_id", None)
    logger.info(
        "invocation session=%s run_id=%s messages=%d",
        session_id,
        input_data.get("run_id", "no-run-id"),
        len(input_data.get("messages", [])),
    )

    async def event_generator() -> AsyncGenerator[str, None]:
        encoder = EventEncoder()
        try:
            async for event in _runner.run(input_data):
                try:
                    yield encoder.encode(event)
                except Exception as encode_error:  # noqa: BLE001
                    logger.exception("failed to encode AG-UI event")
                    yield encoder.encode(
                        RunErrorEvent(
                            message="An internal error occurred while streaming events.",
                            code=type(encode_error).__name__,
                        )
                    )
                    return
        except Exception as stream_error:  # noqa: BLE001
            logger.exception("AG-UI stream failed")
            yield encoder.encode(
                RunErrorEvent(
                    message="An internal error occurred while streaming events.",
                    code=type(stream_error).__name__,
                )
            )

    # The host stamps x-agent-session-id / invocation-id response headers.
    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


if __name__ == "__main__":
    app.run()
