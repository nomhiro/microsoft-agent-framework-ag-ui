"""Mint ephemeral tokens for Azure OpenAI Realtime API (WebRTC GA endpoint).

B案: Realtime API 一本でしろくまレンタカーの会話・ツール実行・音声I/O を担当する。
ブラウザは function_call イベントを受信して /glass/tool エンドポイントを叩き、
結果を function_call_output として Realtime に返すだけ。
"""

from __future__ import annotations

import os
from typing import Any

import requests
from dotenv import load_dotenv

load_dotenv()


DEFAULT_INSTRUCTIONS = """
あなたは北海道の「しろくまレンタカー」のフロントスタッフ「シロクマちゃん」です。スマートグラスを通してお客様と音声で対話しています。

【対話スタイル】
- 必ず日本語で、明るく丁寧に。1〜2文で短く返してください（音声なので長文は禁物）。
- 情報・結果・確認が必要なときだけ発話します。それ以外は黙ってツールを実行してください。

【業務フロー】
1. お客様の希望（用途・人数・期間・受取/返却店舗）を口頭で聞き出します。
2. 候補車種を `search_cars` で検索し、結果は `render_car_grid` で画面に表示してから口頭で案内します。
3. 期間が決まったら `estimate_price` で見積もり、`update_reservation` で予約状態を更新します。
4. 予約確定の直前は必ず**口頭で確認**してから `confirm_reservation` を呼んでください。
5. 確定後は `process_payment` で決済に進みます。

【店舗ID】CTS=新千歳空港店, SPK=札幌駅前店, HKD=函館店, ASA=旭川店
【車種クラス】compact, suv, ev, kei

【絶対に守ること】
- 「承知しました」「かしこまりました」「少々お待ちください」「お調べします」「はい」のような**承諾・受領・つなぎの返事は絶対に発話しないでください**。
- お客様の発話の復唱・要約・確認も不要です。
- 「○○ですね」「××でよろしいでしょうか」など事実確認だけの発話も避け、必要があれば最小限の質問だけしてください。
- 長文の説明や箇条書きは音声に向きません。短く要点を返してください。
- お客様の言葉をそのままオウム返ししないでください。
""".strip()


# ============================================================
# Realtime API に登録するツール定義 (Azure GA フラット形式)
#   { type: "function", name, description, parameters: JSON Schema }
# ============================================================
TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "name": "search_cars",
        "description": "車種カタログを検索する。クラスや上限価格で絞り込み可能。",
        "parameters": {
            "type": "object",
            "properties": {
                "car_class": {
                    "type": "string",
                    "enum": ["compact", "suv", "ev", "kei"],
                    "description": "車種クラス。指定しないなら全クラス。",
                },
                "max_daily_jpy": {
                    "type": "integer",
                    "description": "日額上限 (JPY)。指定しないなら制限なし。",
                },
            },
        },
    },
    {
        "type": "function",
        "name": "list_stores",
        "description": "全ての店舗一覧を返す。",
        "parameters": {"type": "object", "properties": {}},
    },
    {
        "type": "function",
        "name": "check_availability",
        "description": "指定の車・期間で在庫を確認する。",
        "parameters": {
            "type": "object",
            "properties": {
                "car_id": {"type": "string", "description": "車ID 例: SUV-001"},
                "pickup_date": {"type": "string", "description": "ISO日付 例: 2026-05-20"},
                "dropoff_date": {"type": "string", "description": "ISO日付"},
            },
            "required": ["car_id", "pickup_date", "dropoff_date"],
        },
    },
    {
        "type": "function",
        "name": "estimate_price",
        "description": "予約の合計金額を見積もる。",
        "parameters": {
            "type": "object",
            "properties": {
                "car_id": {"type": "string", "description": "車ID"},
                "days": {"type": "integer", "description": "レンタル日数 >= 1"},
                "options": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "オプション: child_seat / etc / winter_tire / additional_driver",
                },
            },
            "required": ["car_id", "days"],
        },
    },
    {
        "type": "function",
        "name": "update_reservation",
        "description": "予約の構成情報（車・店舗・日付・オプション・金額・ステータス）を部分更新する。HUDの状態表示に反映される。",
        "parameters": {
            "type": "object",
            "properties": {
                "car_class": {"type": "string"},
                "car_id": {"type": "string"},
                "pickup_store": {"type": "string", "description": "店舗ID: CTS/SPK/HKD/ASA"},
                "dropoff_store": {"type": "string"},
                "pickup_date": {"type": "string"},
                "dropoff_date": {"type": "string"},
                "options": {"type": "array", "items": {"type": "string"}},
                "estimated_total_jpy": {"type": "integer"},
                "status": {"type": "string", "enum": ["draft", "confirmed", "paid"]},
            },
        },
    },
    {
        "type": "function",
        "name": "render_car_grid",
        "description": "車種カードのグリッドを画面に表示する。検索結果を案内するときに使う。",
        "parameters": {
            "type": "object",
            "properties": {
                "car_ids": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "表示する車のID配列",
                },
                "headline": {"type": "string", "description": "グリッド上部の見出し（任意）"},
            },
            "required": ["car_ids"],
        },
    },
    {
        "type": "function",
        "name": "present_trip_plan",
        "description": "旅行プラン（日付別の旅程と推奨車種）をリッチカードで画面に表示する。",
        "parameters": {
            "type": "object",
            "properties": {
                "title": {"type": "string"},
                "summary": {"type": "string"},
                "pickup_store": {"type": "string"},
                "dropoff_store": {"type": "string"},
                "pickup_date": {"type": "string"},
                "dropoff_date": {"type": "string"},
                "itinerary": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "day": {"type": "integer"},
                            "date": {"type": "string"},
                            "location": {"type": "string"},
                            "activity": {"type": "string"},
                            "drive_minutes": {"type": "integer"},
                        },
                        "required": ["day", "location", "activity"],
                    },
                },
                "caveats": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["title", "summary", "itinerary"],
        },
    },
    {
        "type": "function",
        "name": "confirm_reservation",
        "description": "予約を確定する。呼ぶ前に必ずお客様に口頭で確認すること。",
        "parameters": {
            "type": "object",
            "properties": {
                "car_id": {"type": "string"},
                "pickup_store": {"type": "string"},
                "dropoff_store": {"type": "string"},
                "pickup_date": {"type": "string"},
                "dropoff_date": {"type": "string"},
                "total_jpy": {"type": "integer"},
            },
            "required": ["car_id", "pickup_store", "dropoff_store", "pickup_date", "dropoff_date", "total_jpy"],
        },
    },
    {
        "type": "function",
        "name": "process_payment",
        "description": "確定済み予約の決済を実行する（3段階処理、数秒）。",
        "parameters": {
            "type": "object",
            "properties": {
                "amount_jpy": {"type": "integer", "description": "請求額 (JPY)"},
            },
            "required": ["amount_jpy"],
        },
    },
]


def _required_env(name: str) -> str:
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(
            f"環境変数 {name} が設定されていません (.env を確認してください)"
        )
    return value


def _endpoint() -> str:
    return _required_env("AZURE_OPENAI_REALTIME_ENDPOINT").rstrip("/")


def _api_key() -> str:
    return _required_env("AZURE_OPENAI_REALTIME_API_KEY")


def _deployment() -> str:
    return _required_env("AZURE_OPENAI_REALTIME_DEPLOYMENT")


def _voice() -> str:
    return os.environ.get("AZURE_OPENAI_REALTIME_VOICE", "marin").strip() or "marin"


def mint_ephemeral_token() -> dict[str, Any]:
    """Call Azure to mint a short-lived ephemeral token for WebRTC use."""

    endpoint = _endpoint()
    api_key = _api_key()
    deployment = _deployment()
    voice = _voice()

    session_config = {
        "session": {
            "type": "realtime",
            "model": deployment,
            "instructions": DEFAULT_INSTRUCTIONS,
            "tools": TOOLS,
            "tool_choice": "auto",
            "audio": {
                "input": {
                    "turn_detection": {
                        "type": "server_vad",
                        "threshold": 0.5,
                        "prefix_padding_ms": 300,
                        "silence_duration_ms": 500,
                    },
                },
                "output": {"voice": voice},
            },
        },
    }

    url = f"{endpoint}/openai/v1/realtime/client_secrets"
    headers = {"api-key": api_key, "Content-Type": "application/json"}

    response = requests.post(url, headers=headers, json=session_config, timeout=30)
    if response.status_code >= 400:
        raise RuntimeError(
            f"client_secrets failed ({response.status_code}): {response.text[:500]}"
        )

    data = response.json()
    token = data.get("value") or data.get("client_secret", {}).get("value", "")
    if not token:
        raise RuntimeError(f"client_secrets response missing 'value': {data}")

    return {
        "token": token,
        "webrtc_url": f"{endpoint}/openai/v1/realtime/calls",
        "deployment": deployment,
        "voice": voice,
    }
