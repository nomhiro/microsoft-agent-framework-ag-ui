"""Feature 1: Agentic Chat — basic streaming chat with backend tool calling."""

from __future__ import annotations

from agent_framework import Agent

from ..agent_repair import RepairingAgentFrameworkAgent
from ..llm import build_chat_client
from ..tools import check_availability, estimate_price, list_stores, search_cars

INSTRUCTIONS = """\
あなたは「しろくまレンタカー」のフレンドリーな予約案内係です。
お客様の希望に合わせて車種を提案し、料金や在庫を確認してください。
- 車種は compact / suv / ev / kei の 4 クラスがあります。
- 店舗は新千歳空港店(CTS) / 札幌駅前店(SPK) / 函館店(HKD) / 旭川店(ASA) です。
- 料金や在庫の質問には、必ず提供されているツールを呼び出して回答してください。
"""


def build() -> RepairingAgentFrameworkAgent:
    agent = Agent(
        name="ShirokumaChat",
        instructions=INSTRUCTIONS,
        client=build_chat_client(),
        tools=[search_cars, list_stores, check_availability, estimate_price],
    )
    return RepairingAgentFrameworkAgent(agent=agent, require_confirmation=False)
