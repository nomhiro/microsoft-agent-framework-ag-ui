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


def build_hosted_chat_client() -> OpenAIChatCompletionClient:
    """Chat client for the Microsoft Foundry Hosted Agent runtime (keyless).

    Prefers the platform-injected ``FOUNDRY_PROJECT_ENDPOINT`` +
    ``AZURE_AI_MODEL_DEPLOYMENT_NAME`` and authenticates with
    ``DefaultAzureCredential`` (managed identity in the hosted container,
    ``az login`` locally). When the project endpoint is not present (plain
    local run without the hosting env), it falls back to the key-based
    ``build_chat_client()`` reading the existing ``.env``.

    The endpoint is used with the OpenAI-compatible ``/openai/v1`` surface, so
    the underlying client stays on the same Chat Completions path the PoC was
    validated against — only the static API key is swapped for a refreshing
    Entra bearer token.

    Note: the project-scoped ``/api/projects/<name>/openai/v1`` surface
    requires tokens with the ``https://ai.azure.com`` audience. Passing
    ``credential=`` to the SDK would pin the scope to
    ``https://cognitiveservices.azure.com/.default`` (hardcoded), which the
    gateway rejects with 401 — so we hand the client a bearer-token provider
    with the correct scope as a callable ``api_key`` instead.
    """
    project_endpoint = os.environ.get("FOUNDRY_PROJECT_ENDPOINT")
    if not project_endpoint:
        # No hosting env → reuse the key-based local client unchanged.
        return build_chat_client()

    deployment = os.environ.get("AZURE_AI_MODEL_DEPLOYMENT_NAME") or os.environ.get("FOUNDRY_MODEL")
    if not deployment:
        raise RuntimeError(
            "AZURE_AI_MODEL_DEPLOYMENT_NAME (or FOUNDRY_MODEL) is not set for the hosted client."
        )

    # The SDK awaits the api_key callable, so use the async credential/provider.
    from azure.identity.aio import DefaultAzureCredential, get_bearer_token_provider

    token_provider = get_bearer_token_provider(
        DefaultAzureCredential(), "https://ai.azure.com/.default"
    )
    base_url = project_endpoint.rstrip("/") + "/openai/v1"
    return OpenAIChatCompletionClient(
        model=deployment,
        base_url=base_url,
        api_key=token_provider,
    )
