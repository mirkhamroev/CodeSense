FROM python:3.13-slim AS app
COPY --from=ghcr.io/astral-sh/uv:0.12.8 /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src src
RUN uv sync --frozen --no-dev
COPY migrations migrations
COPY alembic.ini .
ENV PATH="/app/.venv/bin:$PATH"
CMD ["uvicorn","codesense.main:app","--host","0.0.0.0","--port","8000"]

FROM app AS voice
RUN apt-get update \
    && apt-get install -y --no-install-recommends espeak-ng lame ffmpeg \
    && rm -rf /var/lib/apt/lists/*

FROM app AS default
