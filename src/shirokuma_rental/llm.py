"""Foundry chat client factory."""

from __future__ import annotations

import os

from agent_framework.openai import OpenAIChatCompletionClient
from dotenv import load_dotenv

load_dotenv()


def build_chat_client() -> OpenAIChatCompletionClient:
    base_url = os.environ.get("FOUNDRY_BASE_URL")
    model = os.environ.get("FOUNDRY_MODEL")
    api_key = os.environ.get("FOUNDRY_API_KEY")

    if not base_url:
        raise RuntimeError("FOUNDRY_BASE_URL is not set. Copy .env.example to .env and fill it in.")
    if not model:
        raise RuntimeError("FOUNDRY_MODEL is not set.")
    if not api_key or api_key.startswith("__"):
        raise RuntimeError("FOUNDRY_API_KEY is not set (or still placeholder).")

    return OpenAIChatCompletionClient(
        model=model,
        base_url=base_url,
        api_key=api_key,
    )
