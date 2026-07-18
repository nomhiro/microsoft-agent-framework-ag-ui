# Hosted Agent 移植メモ — しろくまレンタカー予約アシスタント

MAF（Microsoft Agent Framework）+ AG-UI で作った予約アシスタント PoC を、
Microsoft Foundry の **Hosted Agent** ランタイムに載せた際の設計判断と知見。

## 結論：採用した方式

**方式2（低レベル `azure-ai-agentserver-invocations` の `InvocationAgentServerHost` +
カスタム `invoke_handler`）** を採用した。

- エントリポイント: `src/shirokuma_rental/hosted.py`
- 既存の `main.py`（4+1 エンドポイントの FastAPI アプリ）は**一切変更せず温存**。
  Hosted 用は並列の追加エントリポイントとして足しただけ。

### なぜ方式1（`InvocationsHostServer` / `ResponsesHostServer`）でないか

`agent-framework-foundry-hosting` の高レベルサーバは「MAF の `Agent` を
Foundry の Responses / Invocations プロトコルに“変換”して」公開する。つまり
**サーバ側がプロトコルを規定する**。本 PoC の主役は AG-UI という
**非 OpenAI・生 SSE の独自プロトコル**（`RunAgentInput` を受け、
`TOOL_CALL_*` / `STATE_SNAPSHOT` / `CUSTOM(function_approval_request)` などの
AG-UI イベントを SSE で返す）であり、高レベルサーバの型に押し込むと
AG-UI のワイヤフォーマットが失われる。

加えて `agent-framework-foundry-hosting` は `agent-framework-core>=1.11.0` を
要求する。PoC は `agent-framework-core==1.4.0` にピンされており、
`RepairingAgentFrameworkAgent`（`AgentFrameworkAgent` のサブクラス）や
`OpenAIChatCompletionClient` の挙動をこのバージョンで検証済み。安易に
core を上げると HITL 修復ロジックや AG-UI の内部挙動が変わるリスクがある。

### なぜ方式2で十分か（＝方式3は不要だった）

`azure-ai-agentserver-invocations`（`azure-ai-agentserver-core` のみに依存＝
starlette + hypercorn）の `InvocationAgentServerHost` は、
**ランタイム契約を丸ごと肩代わりしつつ**、`@app.invoke_handler` で
**HTTP リクエスト/レスポンスの完全な制御**を渡してくれる。adapter が面倒を見る：

- ポート **8088** で listen（`PORT` env で上書き可）、`0.0.0.0` バインド
- `GET /readiness` ヘルスプローブ（`{"status":"healthy"}` を 200 で返す）
- `POST /invocations` を `invoke_handler` にディスパッチ
- セッション ID 管理：`?agent_session_id=` クエリ → `request.state.session_id`、
  レスポンスに `x-agent-session-id` / `x-agent-invocation-id` ヘッダを自動付与
- `SIGTERM` でのグレースフルシャットダウン、OpenTelemetry 計装

`invoke_handler` の中身は、実は
`agent_framework_ag_ui.add_agent_framework_fastapi_endpoint` が内部で回している
**イベントポンプそのもの**を再実装しただけ：

```python
@app.invoke_handler
async def handle_invoke(request):
    payload = await request.json()
    input_data = AGUIRequest.model_validate(payload).model_dump(exclude_none=True)
    async def gen():
        enc = EventEncoder()
        async for event in _runner.run(input_data):   # RepairingAgentFrameworkAgent
            yield enc.encode(event)
    return StreamingResponse(gen(), media_type="text/event-stream", headers={...})
```

これで AG-UI の生 SSE がそのまま `/invocations` から流れる。HITL の
wire format（`function_approval_request` の `id` → 次ターンで
`function_approvals[].id`）も Generative UI のツールイベントも無改変で通る。

したがって「契約を満たす素の FastAPI に張り替える」方式3のフォールバックは不要。
adapter が契約を実装してくれる分、方式2のほうがコード量も少なく堅牢。

## モデル接続（キーレス優先）

`src/shirokuma_rental/llm.py` に `build_hosted_chat_client()` を追加：

- Hosted では `FOUNDRY_PROJECT_ENDPOINT` + `AZURE_AI_MODEL_DEPLOYMENT_NAME` が
  自動注入される。これらを優先し、`DefaultAzureCredential`（Azure 上では
  エージェントのマネージド ID、ローカルでは `az login`）で**キーレス**認証。
- `FOUNDRY_PROJECT_ENDPOINT` が無いローカル実行では、既存の
  `build_chat_client()`（`.env` のキー方式）にフォールバック。
- ポイント：エンドポイントは `{project_endpoint}/openai/v1` を使う。
  `OpenAIChatCompletionClient` は base_url が `/openai/v1` で終わる場合、
  Azure SDK のパス書き換え（`/deployments/{model}/` 挿入で 404 になる）を避けて
  **`AsyncOpenAI` の Chat Completions パスのまま**、静的キーの代わりに
  リフレッシュする Entra ベアラトークンプロバイダを差し込む。
  → PoC が検証済みの Chat Completions 経路を維持したままキーレス化できる
  （Responses API への切替や `FoundryChatClient` 追加は不要）。

`reservation.build()` には後方互換な任意引数 `client=None` を追加しただけで、
`main.py` からの既存呼び出し（引数なし＝キー方式）は不変。

## ローカル検証結果（`uv run`、実 Foundry キーで実行）

`.env` に実キーがあり `FOUNDRY_PROJECT_ENDPOINT` 未設定のため、
`build_hosted_chat_client()` はキー方式にフォールバック。`python -m
shirokuma_rental.hosted` で起動し、adapter が 8088 で listen。

| 検証項目 | 結果 |
|---|---|
| `GET /readiness` | `200 {"status":"healthy"}` |
| `POST /invocations?agent_session_id=sess-abc`（旅行発話） | AG-UI SSE 585 event。`RUN_STARTED` → `TOOL_CALL_*`(**present_trip_plan**=Generative UI) → `TEXT_MESSAGE_*` → `STATE_SNAPSHOT` → `CUSTOM(usage)` → `MESSAGES_SNAPSHOT` → `RUN_FINISHED`。レスポンスに `x-agent-session-id: sess-abc` |
| `POST /invocations`（直接予約発話＝HITL） | ツール連鎖 `check_availability`→`estimate_price`→`update_reservation`→`confirm_reservation` が流れ、`CUSTOM(function_approval_request)` を送出。`value.id` = confirm_reservation の call_id（＝クライアントが `function_approvals[].id` で返すもの）を確認 |

観測した `function_approval_request` イベント（実データ）:

```json
{"type":"CUSTOM","name":"function_approval_request",
 "value":{"id":"call_feDKaXN26ITsuhq9uBNQNFYH",
   "function_call":{"call_id":"call_feDKaXN26ITsuhq9uBNQNFYH","name":"confirm_reservation",
     "arguments":{"car_id":"SUV-002","pickup_store":"CTS","dropoff_store":"CTS",
       "pickup_date":"2026-05-20","dropoff_date":"2026-05-23","total_jpy":43500}}}}
```

→ **AG-UI という独自プロトコルが Hosted Agent の invocations 上でそのまま動く**
ことを、Generative UI と HITL の両方で実証できた。

## ハマった点・知見（記事ネタ）

1. **プロトコルの主導権**。「Foundry に載せる＝Responses API に寄せる」ではない。
   invocations プロトコルは *pass-through*（プラットフォームは中身を解釈しない）。
   だから MAF + AG-UI のような「ハーネス × 独自プロトコル」を**そのまま**運べる。
   これが方式2の肝であり、記事の主張そのもの。

2. **依存の切り分け**。高レベルの `agent-framework-foundry-hosting` は core 1.11+ を
   要求するが、低レベルの `azure-ai-agentserver-invocations` は
   `azure-ai-agentserver-core`（starlette + hypercorn）だけに依存。後者を直接使うと
   既存の agent-framework-core 1.4.0 に触らずに済み、PoC の検証済み挙動を保てる。

3. **キーレス化の落とし穴**。Foundry プロジェクトの OpenAI 互換面は `/openai/v1`。
   `OpenAIChatCompletionClient` に `credential=` を渡すと Azure 経路になるが、
   base_url が `/openai/v1` で終わるときだけ SDK が **AsyncOpenAI のまま**トークン
   プロバイダを使う特別扱いをする（そうでないと `/deployments/{model}/` 挿入で 404）。
   Chat Completions 経路を維持したままキーレス化する鍵。

4. **UTF-8 の初歩的な罠（検証時）**。Windows シェルから `curl -d` で日本語 body を
   送るとコードページのバイト列になり `request.json()` が `UnicodeDecodeError`。
   payload を UTF-8 ファイルに書いて `--data-binary @file` で送ること。コード側の
   バグではない（adapter が正しく不正 UTF-8 を弾いていた）。

5. **セッションはプラットフォーム任せにしない**。invocations はプラットフォームが
   会話履歴を保存しない。AG-UI はクライアントが毎ターン全履歴を replay する設計
   なので相性は良いが、`agent_session_id` を跨いだサーバ側状態が要る場合は
   `$HOME`（セッション FS）や Cosmos などに自前で永続化する必要がある。

## デプロイ結果（実施済み・クラウド検証済み）

`azd up`（azd 1.28.0 + azure.ai.agents extension 1.0.0-beta.5）で
provision + deploy 完了（約3分）。リソースグループ `rg-shirokuma-dev`
（japaneast）に Foundry アカウント `cog-mwd4r2jpe6x42`、プロジェクト
`shirokuma-dev`、ACR、gpt-5.4-mini デプロイメントが作成された。

| 検証項目（クラウド） | 結果 |
|---|---|
| 旅行発話（Generative UI） | AG-UI SSE 512 event。`RUN_STARTED` → `TOOL_CALL_*`(**present_trip_plan**) → `TEXT_MESSAGE_*` → `STATE_SNAPSHOT` → `CUSTOM(usage)` → `MESSAGES_SNAPSHOT` → `RUN_FINISHED` |
| 直接予約発話（HITL 1ターン目） | `check_availability`→`estimate_price`→`update_reservation`→`confirm_reservation` が連鎖し `CUSTOM(function_approval_request)` を送出（wire format はローカルと同一） |
| 承認返却（HITL 2ターン目） | `MESSAGES_SNAPSHOT` の履歴 + `function_approvals:[{id, call_id, name, arguments, approved:true}]` を replay → `TOOL_CALL_RESULT` → 「予約番号 RSV-xxxx で確定しました」 |

→ **AG-UI × Hosted Agent のフル機能パリティ（Generative UI + HITL 往復）を
クラウドで実証**。

### デプロイでハマった点（追加の記事ネタ）

6. **`infra: provider: microsoft.foundry` が Bicep-less の正体**。
   ドキュメントは「`azd ai agent init` は Bicep-less がデフォルト。infra は
   azure.yaml から合成される」と言うが、その配線は azure.yaml 末尾の
   `infra: provider: microsoft.foundry`（公式サンプルで発見）。これが無いと
   azd は標準 Bicep プロバイダにフォールバックし
   `infra/main.bicep が無い` エラーと Docker `imgId` エラー（azd core 側の
   パッケージング）で二重に失敗する。手書き azure.yaml 派は必須。

7. **エージェントの env は `environmentVariables:`（list形式）**。
   azd 本体のスキーマにある `env:`（map形式）は extension に**無視される**。
   コンテナ内で `AZURE_AI_MODEL_DEPLOYMENT_NAME` が未設定になり readiness
   到達前にクラッシュ → `session_not_ready` (424)。ログは
   `azd ai agent monitor --session-id <id>` で見る。

8. **プロジェクトエンドポイントの `/openai/v1` は audience が
   `https://ai.azure.com`**。ローカル検証した `{account}.openai.azure.com`
   と違い、`{account}.services.ai.azure.com/api/projects/{project}/openai/v1`
   は cognitiveservices audience のトークンを 401 で弾く（実測）。しかし
   agent-framework の `OpenAIChatCompletionClient(credential=...)` はスコープを
   `https://cognitiveservices.azure.com/.default` に**ハードコード**している。
   回避策: `azure.identity.aio` の `get_bearer_token_provider(cred,
   "https://ai.azure.com/.default")` を **callable `api_key`** として渡す
   （SDK は api_key callable を await するので async 版が必須）。

9. **ロールは自動割り当てされない＋名前が変わった**。azd up 後も
   Instance Identity にはモデル呼び出し権限が無く 401 `PermissionDenied`。
   ドキュメントの言う `Azure AI User` ロールは現テナントでは **`Foundry User`**
   （同一 GUID `53ca6127-db72-4b80-b1b0-d745d6d5456d`）に改名されている
   （公式も「rename rolls out 中」と明記）。`Cognitive Services OpenAI User`
   だけでは不十分（プロジェクト data plane の API/Operation チェックで弾かれる）。
   Foundry アカウントスコープで `Foundry User` を割り当てて解決。

10. **identity は2つあり、両方にロールが要る**。`azd ai agent show` が出す
    **Instance Identity** と **Blueprint Principal** は別物で、セッション
    コンテナはどちらの identity のトークンも使い得る。Instance 側だけに
    ロールを付けると **セッション単位で成功/失敗が固着**する（コンテナが
    トークンをキャッシュするため、同一セッションはリトライしても失敗のまま。
    実測 4/5 成功・1/5 固着失敗）。Blueprint Principal にも同じ
    `Foundry User` を割り当てると、固着していたセッションも（authz キャッシュ
    更新後）成功に転じた。ロール伝播は数分かかる。

## フロントエンド込みの動作確認（hosted_proxy）

既存フロント (`static/index.html`) は同一オリジン `/reservation` に POST する
設計で、Hosted Agent の invocations エンドポイントは Entra Bearer 必須のため
ブラウザから直接は叩けない。`src/shirokuma_rental/hosted_proxy.py`（追加）が
`/ui` の静的配信と `/reservation` → クラウド `/invocations` の転送
（`DefaultAzureCredential` で `https://ai.azure.com/.default` の Bearer 付与、
AG-UI の `threadId` を `agent_session_id` に写像）を行う。

```bash
az login   # Foundry User 相当のロールを持つユーザ
uv run python -m shirokuma_rental.hosted_proxy
# → http://127.0.0.1:8899/ui/ を開く。フロントは無改変
```

Playwright での E2E 実測: メッセージ送信 → ツールチェーン表示 →
承認カード描画 → 「✓ 予約を確定する」クリック → 予約番号 RSV-xxxx 確定、
まで全部クラウドの Hosted Agent 相手に動作。

### 運用コマンド

```bash
azd ai agent show shirokuma-reservation        # ステータス・エンドポイント・identity
azd ai agent sessions list shirokuma-reservation
azd ai agent monitor shirokuma-reservation --session-id <id>   # コンテナログ
```

- ランタイムで注入される env（`FOUNDRY_PROJECT_ENDPOINT` /
  `AZURE_AI_MODEL_DEPLOYMENT_NAME` / `APPLICATIONINSIGHTS_CONNECTION_STRING`）に
  依存。`.env` はイメージに焼かない（`.dockerignore` で除外済み）。

## 追補：下書き記事準拠の方式1（`InvocationsHostServer`）へ切替

記事の下書きに合わせ、デプロイするエントリポイントを高レベルの
`agent_framework_foundry_hosting.InvocationsHostServer` 版
（`hosted_maf.py`）に切り替えた（AG-UI は必須としない方針に変更）。

- 依存: `agent-framework-foundry-hosting`（1.0.0a260709）と
  `agent-framework-foundry`（`FoundryChatClient` 用）を追加。
  `agent-framework-core` は **1.4.0 → 1.11.0** に上がった
  （`agent-framework-openai` / `agent-framework-foundry` は 1.10.1）が、
  既存のローカル AG-UI アプリ（main.py / RepairingAgentFrameworkAgent）は
  **Generative UI（present_trip_plan イベント列）も HITL 承認往復
  （function_approval_request → 承認 → 予約確定）もリグレッションなし**を
  実測確認。当初の「core を上げると危ない」という懸念は杞憂だった。
  なお検証時の注意: AG-UI の承認レジストリは `{thread_id}:{request_id}`
  でスコープされる（`_agent_run.py`）ため、**2ターン目の `threadId` を
  1ターン目と変えると「no matching pending approval request」で拒否**され、
  LLM には tool_call への応答欠落として 400 が返る。curl 手検証で
  threadId を書き換えないこと。レジストリはプロセス内メモリなので、
  Hosted 環境ではセッション（コンテナ）が同一である必要もある。
- `InvocationsHostServer` の実体は `InvocationAgentServerHost` の
  **70行の薄いサブクラス**で、ワイヤを `{"message", "stream"}` →
  `{"response", "session_id"}`（テキストのみ）に固定する。
- **トレードオフ（実測）**: AG-UI 用エージェントをそのまま渡すと、
  `present_trip_plan` の **ツール引数 JSON が response のテキストに素通し**
  で出てくる。Generative UI / HITL（`function_approval_request`）は
  このワイヤでは表現できない。→ `hosted_maf.py` はテキスト完結の
  エージェント（search_cars / list_stores / check_availability /
  estimate_price のみ、UI ツールと承認ゲート付き confirm は除外）を組む。
- モデル接続は公式サンプルどおり `FoundryChatClient`（project endpoint +
  `DefaultAzureCredential`）。llm.py の audience 回避策（方式2用）は不要
  （FoundryChatClient が内部で正しい audience を使う）。
- クラウド検証（v4）: `azd ai agent invoke shirokuma-reservation
  '{"message": "..."}'` で車種提案の日本語応答、`--session-id` 指定の
  追撃ターンで**文脈維持**（「7人乗りのSUVだと3日間で？」→ 前ターンの
  日程から 43,500円）。ウォームセッションの応答は 2.3s。
- `hosted.py`（方式2・AG-UI 生 SSE）は**温存**。Dockerfile の CMD を
  切り替えるだけで戻せる。記事では「高レベル＝最短で載る／低レベル＝
  独自プロトコルを運べる」の対比として両方を見せられる。

## 追加・変更ファイル

| ファイル | 種別 | 内容 |
|---|---|---|
| `src/shirokuma_rental/hosted_maf.py` | 追加 | **デプロイ中のエントリポイント（下書き準拠・方式1）**。`InvocationsHostServer` にテキスト完結の予約アシスタントを渡す |
| `src/shirokuma_rental/hosted.py` | 追加 | 方式2（温存）。`InvocationAgentServerHost` + `invoke_handler` で reservation を AG-UI SSE として `/invocations` 公開 |
| `src/shirokuma_rental/llm.py` | 変更（追加のみ） | `build_hosted_chat_client()` を追加（キーレス優先／ローカルはキー方式にフォールバック） |
| `src/shirokuma_rental/endpoints/reservation.py` | 変更（後方互換） | `build(client=None)` に。既存の引数なし呼び出しは不変 |
| `azure.yaml` | 追加 | Hosted Agent マニフェスト（`infra: provider: microsoft.foundry` + `environmentVariables` list 形式が必須ポイント） |
| `Dockerfile` | 追加 | linux/amd64・uv・8088 起動 |
| `.dockerignore` | 追加 | `.env` 等を除外 |
| `pyproject.toml` | 変更 | `azure-ai-agentserver-invocations`・`azure-identity` を追加 |
