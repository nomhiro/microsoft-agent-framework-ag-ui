"""Feature 3: Human in the Loop — confirm reservations with user approval."""

from __future__ import annotations

from agent_framework import Agent

from ..agent_repair import RepairingAgentFrameworkAgent
from ..llm import build_chat_client
from ..tools import (
    check_availability,
    confirm_reservation,
    estimate_price,
    list_stores,
    search_cars,
)

INSTRUCTIONS = """\
あなたは「しろくまレンタカー」の予約担当エージェントです。
お客様の希望をヒアリングし、車種・期間・店舗・料金見積もりが揃ったら
`confirm_reservation` ツールを呼んで予約を確定してください。
このツールはユーザーの承認が必要なので、呼び出し時の引数を丁寧に整えてください。
"""


def build() -> RepairingAgentFrameworkAgent:
    agent = Agent(
        name="ShirokumaBooking",
        instructions=INSTRUCTIONS,
        client=build_chat_client(),
        tools=[
            search_cars,
            list_stores,
            check_availability,
            estimate_price,
            confirm_reservation,
        ],
    )
    return RepairingAgentFrameworkAgent(agent=agent, require_confirmation=True)
