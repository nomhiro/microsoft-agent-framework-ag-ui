"""FastAPI router for /glass voice-mode helper endpoints."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException

from ..realtime_token import mint_ephemeral_token


router = APIRouter()


@router.get("/glass/realtime/token")
def glass_realtime_token() -> dict:
    """Mint and return a short-lived ephemeral token for the browser to use."""
    try:
        return mint_ephemeral_token()
    except Exception as exc:  # noqa: BLE001 — surface error message to client
        raise HTTPException(status_code=500, detail=str(exc)) from exc
