"""POST /glass/tool — Realtime からの function_call をサーバ側で実行するエンドポイント.

B案構成では、ブラウザが Realtime から function_call_arguments.done を受信した時点で
このエンドポイントを叩き、結果を function_call_output として Realtime に返す。
"""

from __future__ import annotations

import asyncio
import inspect
from typing import Any

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from .. import tools as t


router = APIRouter()


# ブラウザ側からの呼び出しを受けるツール群。
# tools.py の FunctionTool / @tool でラップされたオブジェクトをそのまま参照する。
_DISPATCH: dict[str, Any] = {
    "search_cars": t.search_cars,
    "list_stores": t.list_stores,
    "check_availability": t.check_availability,
    "estimate_price": t.estimate_price,
    "update_reservation": t.update_reservation,
    "render_car_grid": t.render_car_grid,
    "confirm_reservation": t.confirm_reservation,
    "process_payment": t.process_payment,
}

# クライアント側でのみレンダリングする declaration-only ツール。
# サーバ側では実行せず、引数をそのままエコー（render 用の payload を Realtime に返す）
_CLIENT_RENDER_ONLY = {"render_booking_form", "present_trip_plan"}


class ToolCallRequest(BaseModel):
    name: str
    arguments: dict[str, Any] = {}


@router.post("/glass/tool")
async def glass_tool(req: ToolCallRequest) -> dict[str, Any]:
    name = req.name
    args = req.arguments or {}

    # 1) クライアントレンダリング専用 → 引数をエコーするだけ
    if name in _CLIENT_RENDER_ONLY:
        return {"ok": True, "name": name, "result": {"display": name, **args}}

    # 2) 既存ツールにディスパッチ
    fn = _DISPATCH.get(name)
    if fn is None:
        raise HTTPException(status_code=404, detail=f"unknown tool: {name}")

    try:
        result = fn(**args)
        # process_payment は async なので await が必要
        if inspect.isawaitable(result):
            result = await result
    except TypeError as exc:
        raise HTTPException(status_code=400, detail=f"bad args: {exc}") from exc
    except Exception as exc:  # noqa: BLE001 — Realtime に渡すためメッセージ化
        return {"ok": False, "name": name, "error": str(exc)}

    return {"ok": True, "name": name, "result": result}
