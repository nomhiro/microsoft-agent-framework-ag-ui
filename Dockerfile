# Microsoft Foundry Hosted Agent container for the Shirokuma Rental PoC.
#
# Contract (see hosted-agent-contract docs): linux/amd64, plain HTTP on 8088,
# GET /readiness health probe, POST /invocations protocol endpoint. The
# azure-ai-agentserver-invocations adapter (driven by shirokuma_rental.hosted)
# implements all of that; this image just installs deps and launches it.
#
# The platform injects FOUNDRY_PROJECT_ENDPOINT / AZURE_AI_MODEL_DEPLOYMENT_NAME
# / APPLICATIONINSIGHTS_CONNECTION_STRING at runtime; auth is keyless via the
# agent's managed identity (DefaultAzureCredential). Do NOT bake .env into the
# image.

FROM --platform=linux/amd64 python:3.12-slim

# uv for fast, lockfile-faithful installs.
COPY --from=ghcr.io/astral-sh/uv:latest /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/app/.venv \
    PORT=8088

WORKDIR /app

# Install dependencies first (better layer caching). prerelease="allow" is in
# pyproject; --no-install-project avoids needing the source at this layer.
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-install-project --no-dev

# Now bring in the source and install the project itself.
COPY src ./src
RUN uv sync --frozen --no-dev

EXPOSE 8088

# server.run() binds 0.0.0.0:$PORT (default 8088) and serves /readiness +
# /invocations; SIGTERM triggers graceful shutdown (handled by the adapter).
# - hosted_maf: high-level InvocationsHostServer ({"message"} → {"response"})
# - hosted:     low-level custom handler (AG-UI raw SSE) — swap CMD to use it
CMD ["uv", "run", "--no-dev", "python", "-m", "shirokuma_rental.hosted_maf"]
