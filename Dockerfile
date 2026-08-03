# Multi-stage: the runtime image carries no build tooling and no dev extras.
#
# Only the base dependency set is installed — not `voice`, `ml`, or `guardrails`.
# Those pull torch and spaCy and would multiply the image size for capabilities
# the API does not need at runtime: the call recordings and the intent model are
# build artefacts, produced by `make audio` and `make train-intent`.

FROM python:3.12-slim AS base
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy
COPY --from=ghcr.io/astral-sh/uv:0.9.5 /uv /usr/local/bin/uv
WORKDIR /app

FROM base AS deps
# Dependencies resolve from the lockfile alone, so this layer is cached until
# pyproject or uv.lock actually change.
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project

FROM base AS api
COPY --from=deps /app/.venv /app/.venv
COPY pyproject.toml uv.lock README.md ./
COPY src/ ./src/
COPY data/samples/ ./data/samples/
RUN uv sync --frozen --no-dev

ENV PATH="/app/.venv/bin:$PATH" \
    V2V_DB_PATH=/data/bank.db

# Seed on start so a fresh volume is usable, then serve.
RUN printf '#!/bin/sh\nset -e\npython -m v2v_agent.pipeline.seed\nexec uvicorn v2v_agent.api.main:app --host 0.0.0.0 --port 8000\n' > /usr/local/bin/start \
    && chmod +x /usr/local/bin/start

EXPOSE 8000
CMD ["start"]
