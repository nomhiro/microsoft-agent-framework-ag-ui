# しろくまレンタカー: Microsoft Agent Framework × AG-UI PoC

Microsoft Agent Framework (MAF) と AG-UI プロトコルを組み合わせて、レンタカー予約エージェントを構築する PoC です。**AG-UI Dojo は使わず**、HTML+JS の自前最小 UI が同梱されており、サーバー起動だけで 4 機能すべての動作確認ができます。

**動作確認済み機能**: Agentic Chat / Human in the Loop / Shared State / Agentic Generative UI

## ⚠️ セキュリティ注意

このリポジトリを構築する過程で Foundry API キーがチャット履歴に平文で残ったため、必ず Azure Portal で **キーを再生成 (ローテーション)** してください。新しい鍵を `.env` ファイルに設定します。`.env` は `.gitignore` で除外済みです。

## なぜ Dojo ではなく自前 UI なのか

公式の AG-UI Dojo (CopilotKit ベース React フロントエンド) は、Microsoft Agent Framework Python integration において **history serialization に既知のバグ** があり、`assistant.tool_calls` を空配列 `[]` にして送ってきます。これにより multi-turn の tool 呼び出しが全て失敗します。

詳細: [microsoft/agent-framework#5941](https://github.com/microsoft/agent-framework/issues/5941) (本 PoC で発見・報告)

切り分けにより、**サーバー側 (`agent_framework_ag_ui`) は正しく動作している** ことが判明 (公式 Python `AGUIChatClient` ベースの CLI では multi-turn 動作)。本 PoC では `@ag-ui/client` 等の依存もなしに、`fetch` + `ReadableStream` で SSE を直接パースする HTML 1 ファイルの UI を同梱しています。

## セットアップ

```powershell
# 1. 依存をインストール (prerelease 許可済み)
uv sync

# 2. 環境変数ファイルを作成し、新しい API キーを記入
Copy-Item .env.example .env
# .env を開いて FOUNDRY_API_KEY を編集
```

`.env` に設定する値:

| キー | 内容 |
|---|---|
| `FOUNDRY_BASE_URL` | Foundry プロジェクトの推論エンドポイント (末尾 `/openai/v1`、`/responses` は含めない) |
| `FOUNDRY_MODEL` | デプロイ名 (例: `gpt-4o-mini`) |
| `FOUNDRY_API_KEY` | ローテーション後の新しい API キー |

## 起動

```powershell
uv run python -m shirokuma_rental.main
```

ブラウザで **<http://localhost:8888/ui/>** (もしくは <http://localhost:8888/> でリダイレクト) を開きます。

## 画面

左サイドバーで 4 機能を切替、メインエリアでチャット、右サイドバーで `ReservationState` と SSE イベントログを観察できます。タブ切替で会話が自動リセットされます。

| タブ | サンプル発話 | 期待動作 |
|---|---|---|
| **Agentic Chat** | (1) 「新千歳空港で借りられる SUV を教えて」<br>(2) 「最安の方を 2026-05-20 から 2026-05-22 で借りたら料金は?」 | multi-turn で `search_cars` / `estimate_price` 等を呼んで応答 |
| **Human in the Loop** | 「車種 SUV-001 を 2026-05-20〜2026-05-22 で札幌駅前(SPK)から函館(HKD)に予約確定して」 | 黄色い承認パネルが出て、[承認] で `RSV-...` 予約 ID 発行 |
| **Shared State** | 「ピックアップを札幌駅前、ドロップオフを函館、SUV で 2026-05-24 から 2026-05-25 に借りたい」 | 右パネルの `ReservationState` JSON が逐次更新 |
| **Agentic Generative UI** | 「3 万円の決済を進めて」 | `process_payment` が 3 段階の sleep を経て領収書番号付き応答 |

## アーキテクチャ

```
src/shirokuma_rental/
├── main.py                      FastAPI app + 4 AG-UI エンドポイント + /ui 静的配信
├── llm.py                       Foundry OpenAIChatCompletionClient ファクトリ
├── data.py                      モックの車種カタログ・店舗データ
├── state.py                     ReservationState (Pydantic)
├── tools.py                     @tool 関数群 (search/check/estimate/confirm/payment/update)
├── agent_repair.py              【workaround】AG-UI history の orphan tool_calls を補修
├── endpoints/
│   ├── agentic_chat.py          Feature 1
│   ├── human_in_the_loop.py     Feature 3
│   ├── shared_state.py          Feature 6
│   └── agentic_generative_ui.py Feature 4
└── static/
    └── index.html               自前最小 Web UI (AG-UI SSE クライアント)
```

## HITL の wire format ノート

MAF の Human in the Loop は AG-UI 標準ではない **MAF 独自拡張** で、wire format は以下のように動きます (本 PoC の調査で判明):

### サーバー → クライアント

`@tool(approval_mode="always_require")` の tool 呼び出しが必要になると、サーバーは以下の **2 種類** のイベントを並行して emit します:

1. **`CustomEvent`** (`type=CUSTOM`, `name=function_approval_request`):
   ```json
   {
     "type": "CUSTOM",
     "name": "function_approval_request",
     "value": {
       "id": "<approval-content-id>",       // ← これが pending_approvals レジストリのキー
       "function_call": { "call_id": "...", "name": "confirm_reservation", "arguments": {...} }
     }
   }
   ```
2. **`TOOL_CALL_START/ARGS/END`** で `confirm_changes` という synthetic tool (UI 表示用、id は別物)

クライアントは **CustomEvent の `value.id`** を承認応答に使う必要があります (confirm_changes の tool_call_id では `Rejected approval response: no matching pending approval request` でエラーになる)。

### クライアント → サーバー

承認/拒否は次ターンの user message に `function_approvals` 配列フィールドを付けて送ります:

```json
{
  "role": "user",
  "content": "",
  "function_approvals": [{
    "id": "<CustomEvent の value.id>",
    "call_id": "<内側 tool の call_id>",
    "name": "<内側 tool 名 (e.g. confirm_reservation)>",
    "arguments": <内側 tool の引数オブジェクト>,
    "approved": true
  }]
}
```

サーバー側 (`agent_framework_ag_ui._message_adapters.py` line 826-846) がこれを `function_approval_response` content に変換し、`_resolve_approval_responses` が pending_approvals レジストリと照合して、approved なら実 tool (`confirm_reservation`) を実行します。

## トラブルシューティング

| 症状 | 対策 |
|---|---|
| 401 / 403 | `FOUNDRY_API_KEY` がローテーション後の値か確認 |
| `/openai/v1/responses` で 404 | `FOUNDRY_BASE_URL` の末尾が `/openai/v1` で止まっているか確認 |
| 2 ターン目以降で `tool_call_ids did not have response messages` | `static/index.html` の history 構築ロジックがオフ。`assistant.tool_calls.id` をちゃんと保持して送れているか開発者ツールの Network タブで確認 |
| HITL で `no matching pending approval request` | `function_approvals[].id` に CustomEvent (`name=function_approval_request`) の `value.id` を入れているか確認 (confirm_changes の tool_call_id ではない) |

## 参考

- [Microsoft Learn: AG-UI Integration with Agent Framework](https://learn.microsoft.com/agent-framework/integrations/ag-ui/)
- [Issue #5941: Multi-turn tool calls fail with both Responses API and Chat Completions API](https://github.com/microsoft/agent-framework/issues/5941) (本 PoC で発見・報告)
- [Microsoft Agent Framework GitHub](https://github.com/microsoft/agent-framework)
- [CopilotKit/CopilotKit#3884: tool result messages missing on subsequent turns](https://github.com/CopilotKit/CopilotKit/issues/3884) (関連 Issue)
