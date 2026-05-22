"""Feature 4: Agentic Generative UI — long-running tool with streaming progress."""

from __future__ import annotations

from agent_framework import Agent

from ..agent_repair import RepairingAgentFrameworkAgent
from ..llm import build_chat_client
from ..tools import process_payment

INSTRUCTIONS = """\
あなたは「しろくまレンタカー」の決済処理エージェントです。
お客様から決済の依頼を受けたら、必ず `process_payment` ツールを呼び出して
カード認証・与信・売上計上の各段階を順に実行してください。
処理は数秒かかります。完了後、領収書番号をお客様に伝えてください。
"""


def build() -> RepairingAgentFrameworkAgent:
    agent = Agent(
        name="ShirokumaPayment",
        instructions=INSTRUCTIONS,
        client=build_chat_client(),
        tools=[process_payment],
    )
    return RepairingAgentFrameworkAgent(agent=agent, require_confirmation=False)
