"""Feature 6: Shared State — bidirectional sync of reservation state."""

from __future__ import annotations

from agent_framework import Agent

from ..agent_repair import RepairingAgentFrameworkAgent
from ..llm import build_chat_client
from ..state import ReservationState
from ..tools import (
    check_availability,
    estimate_price,
    list_stores,
    search_cars,
    update_reservation,
)

INSTRUCTIONS = """\
あなたは「しろくまレンタカー」の予約アシスタントです。
お客様との対話を通じて予約情報を組み立て、変更がある度に必ず
`update_reservation` ツールで現在の予約状態を更新してください。
状態はサイドパネルに表示されるので、お客様はリアルタイムで確認できます。
"""


def build() -> RepairingAgentFrameworkAgent:
    agent = Agent(
        name="ShirokumaStateful",
        instructions=INSTRUCTIONS,
        client=build_chat_client(),
        tools=[
            search_cars,
            list_stores,
            check_availability,
            estimate_price,
            update_reservation,
        ],
    )
    return RepairingAgentFrameworkAgent(
        agent=agent,
        state_schema=ReservationState,
        predict_state_config={
            "reservation": {"tool": "update_reservation", "tool_argument": "*"},
        },
        require_confirmation=False,
    )
