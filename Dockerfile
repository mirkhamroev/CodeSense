FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:0.12.8 /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
COPY src src
RUN uv sync --frozen --no-dev
COPY migrations migrations
COPY alembic.ini .
ENV PATH="/app/.venv/bin:$PATH"
CMD ["uvicorn","codesense.main:app","--host","0.0.0.0","--port","8000"]
