"""FastAPI app exposing 4 AG-UI endpoints for the Shirokuma Rental PoC."""

from __future__ import annotations

from pathlib import Path

from agent_framework_ag_ui import add_agent_framework_fastapi_endpoint
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from .endpoints import (
    agentic_chat,
    agentic_generative_ui,
    glass_realtime,
    glass_tool,
    human_in_the_loop,
    reservation,
    shared_state,
)

_STATIC_DIR = Path(__file__).parent / "static"

app = FastAPI(title="しろくまレンタカー AG-UI PoC")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.get("/")
def root() -> RedirectResponse:
    return RedirectResponse("/ui/")


@app.get("/ui/")
def ui_index() -> FileResponse:
    return FileResponse(_STATIC_DIR / "index.html")


@app.get("/glass")
@app.get("/glass/")
def glass_index() -> FileResponse:
    return FileResponse(_STATIC_DIR / "glass.html")


app.mount("/ui", StaticFiles(directory=_STATIC_DIR, html=True), name="static")

app.include_router(glass_realtime.router)
app.include_router(glass_tool.router)


add_agent_framework_fastapi_endpoint(app, reservation.build(), "/reservation")
add_agent_framework_fastapi_endpoint(app, agentic_chat.build(), "/agentic_chat")
add_agent_framework_fastapi_endpoint(app, human_in_the_loop.build(), "/human_in_the_loop")
add_agent_framework_fastapi_endpoint(app, shared_state.build(), "/shared_state")
add_agent_framework_fastapi_endpoint(
    app, agentic_generative_ui.build(), "/agentic_generative_ui"
)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8888)
