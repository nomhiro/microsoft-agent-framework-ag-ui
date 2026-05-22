"""Multi-turn smoke test using the official AGUIChatClient.

This bypasses AG-UI Dojo entirely and talks to our local /agentic_chat
endpoint directly via the Python AG-UI client. The goal is to determine
whether multi-turn tool-call replay works when the *client* is the official
Python one — which would isolate the bug to the Dojo (browser) frontend.
"""

from __future__ import annotations

import asyncio
import sys

from agent_framework import Agent
from agent_framework_ag_ui import AGUIChatClient


async def main() -> int:
    server_url = "http://127.0.0.1:8888/agentic_chat"
    print(f"Connecting to: {server_url}\n", flush=True)

    chat_client = AGUIChatClient(endpoint=server_url)
    agent = Agent(
        name="SmokeClient",
        client=chat_client,
        instructions="You are a friendly assistant talking to a Shirokuma rental staff agent.",
    )
    thread = agent.create_session()

    turns = [
        "新千歳空港で借りられる軽自動車を教えて",
        "そのうち最安の車を 2026-05-20 から 2026-05-22 で借りたら料金はいくら?",
    ]

    for i, message in enumerate(turns, 1):
        print(f"\n=== Turn {i}: USER ===")
        print(message)
        print(f"\n=== Turn {i}: ASSISTANT ===")
        try:
            async for chunk in agent.run(message, session=thread, stream=True):
                if getattr(chunk, "text", None):
                    print(chunk.text, end="", flush=True)
            print()
        except Exception as exc:  # noqa: BLE001
            print(f"\n*** Turn {i} FAILED: {type(exc).__name__}: {exc}")
            return 2

    print("\n--- All turns completed without exception. ---")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
