"""ローカル UI → Hosted Agent 動作確認用プロキシ.

既存フロント (static/index.html) は同一オリジンの ``/reservation`` に
AG-UI RunAgentInput を POST する設計。Hosted Agent の invocations
エンドポイントは Entra Bearer トークン必須でブラウザから直接叩けないため、
このプロキシが ``/reservation`` を受けて Bearer トークンを付与し、
クラウドの ``/invocations`` へ転送して SSE をそのまま流し返す。

起動:
    uv run python -m shirokuma_rental.hosted_proxy
    → http://127.0.0.1:8899/ui/ をブラウザで開く

前提: ``az login`` 済みで、そのユーザに Foundry アカウントの
``Foundry User``（または同等）ロールがあること。

エンドポイントは HOSTED_AGENT_INVOCATIONS_URL 環境変数で上書き可能。
"""

from __future__ import annotations

import os
from pathlib import Path

import httpx
from azure.identity import DefaultAzureCredential, get_bearer_token_provider
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

DEFAULT_INVOCATIONS_URL = (
    "https://cog-mwd4r2jpe6x42.services.ai.azure.com"
    "/api/projects/shirokuma-dev/agents/shirokuma-reservation"
    "/endpoint/protocols/invocations?api-version=v1"
)
INVOCATIONS_URL = os.environ.get("HOSTED_AGENT_INVOCATIONS_URL", DEFAULT_INVOCATIONS_URL)

# invocations 面の audience は https://ai.azure.com (cognitiveservices ではない)
_token = get_bearer_token_provider(DefaultAzureCredential(), "https://ai.azure.com/.default")

_STATIC_DIR = Path(__file__).parent / "static"

app = FastAPI(title="しろくまレンタカー Hosted Agent proxy")


@app.get("/")
def root() -> RedirectResponse:
    return RedirectResponse("/ui/")


@app.get("/ui/")
def ui_index() -> FileResponse:
    return FileResponse(_STATIC_DIR / "index.html")


app.mount("/ui", StaticFiles(directory=_STATIC_DIR, html=True), name="static")


@app.post("/reservation")
async def proxy_reservation(request: Request) -> StreamingResponse:
    body = await request.body()
    # AG-UI の threadId をそのままセッション ID として使い、
    # 同一スレッドの会話が同一セッションコンテナに載るようにする。
    try:
        import json

        thread_id = json.loads(body).get("threadId", "")
    except Exception:  # noqa: BLE001
        thread_id = ""
    url = INVOCATIONS_URL + (f"&agent_session_id={thread_id}" if thread_id else "")

    client = httpx.AsyncClient(timeout=httpx.Timeout(300.0, connect=10.0))
    upstream_request = client.build_request(
        "POST",
        url,
        content=body,
        headers={
            "Authorization": f"Bearer {_token()}",
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
        },
    )
    upstream = await client.send(upstream_request, stream=True)

    async def gen():
        try:
            async for chunk in upstream.aiter_bytes():
                yield chunk
        finally:
            await upstream.aclose()
            await client.aclose()

    return StreamingResponse(
        gen(),
        status_code=upstream.status_code,
        media_type=upstream.headers.get("content-type", "text/event-stream"),
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


if __name__ == "__main__":
    import uvicorn

    print(f"Proxying /reservation -> {INVOCATIONS_URL}")
    uvicorn.run(app, host="127.0.0.1", port=8899)
