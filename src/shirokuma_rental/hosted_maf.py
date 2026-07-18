"""Microsoft Foundry Hosted Agent entrypoint — high-level InvocationsHostServer.

The draft-article path: take the plain MAF ``Agent`` (no AG-UI wrapper) and
hand it to ``agent_framework_foundry_hosting.InvocationsHostServer``, which is
a thin subclass of ``InvocationAgentServerHost`` that wires its own
``invoke_handler``. The server — not us — defines the wire format:

* request:  ``{"message": "...", "stream": bool}``
* response: ``{"response": "...", "session_id": "..."}`` (or a plain text
  stream when ``stream=true``)

Trade-off vs ``hosted.py`` (the low-level custom-handler variant): the AG-UI
events (Generative UI tool calls, ``function_approval_request`` HITL wire,
state snapshots) are *not* representable in this payload — only the agent's
final text survives. In exchange, the entrypoint is ~10 lines.

Because only text survives this wire, the agent here is a text-first variant
of the reservation assistant: the Generative-UI tools (``present_trip_plan``
/ ``render_car_grid`` / ``render_booking_form``) and the approval-gated
``confirm_reservation`` are omitted — their events cannot be expressed in the
``{"response": text}`` payload.

Model access follows the official sample: ``FoundryChatClient`` against the
platform-injected ``FOUNDRY_PROJECT_ENDPOINT`` with ``DefaultAzureCredential``
(managed agent identity in the container, ``az login`` locally).
"""

from __future__ import annotations

import os

from agent_framework import Agent
from agent_framework.foundry import FoundryChatClient
from agent_framework_foundry_hosting import InvocationsHostServer
from azure.identity import DefaultAzureCredential

from .tools import check_availability, estimate_price, list_stores, search_cars

INSTRUCTIONS = """\
あなたは「しろくまレンタカー」の予約アシスタントです。テキストのみで応対します。

- ユーザーの用途・人数・期間から、`search_cars` で候補を検索して提案する。
- 期間が分かれば `check_availability` で在庫を確認し、`estimate_price` で見積もる。
- 店舗は CTS=新千歳空港店 / SPK=札幌駅前店 / HKD=函館店 / ASA=旭川店（`list_stores`）。
- 回答は日本語で簡潔に。候補は箇条書きで車種名・定員・日額を示す。
- 予約の確定・決済はこの窓口では行わない（Web の予約画面を案内する）。
"""

client = FoundryChatClient(
    project_endpoint=os.environ["FOUNDRY_PROJECT_ENDPOINT"],
    model=os.environ["AZURE_AI_MODEL_DEPLOYMENT_NAME"],
    credential=DefaultAzureCredential(),
)

agent = Agent(
    name="ShirokumaReservationAssistant",
    instructions=INSTRUCTIONS,
    client=client,
    tools=[search_cars, list_stores, check_availability, estimate_price],
)

server = InvocationsHostServer(agent)


if __name__ == "__main__":
    server.run()
