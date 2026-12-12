"""ZEHNMIND's OpenAI-compatible REST services."""
import os
import time
from contextlib import contextmanager

import httpx
from fastapi import HTTPException
from sqlalchemy import text

BASE = "https://api.zehnmind.com/v1/"
EMBEDDING = "zehn-embed"
MODELS = {"embeddings": EMBEDDING, "audio/transcriptions": "zehn-whisper",
          "audio/speech": "omnivoice", "rerank": "zehn-rerank"}


class ProviderError(HTTPException):
    """Request already handled by the provider retry policy."""


@contextmanager
def service_slot(path):
    # All Compose processes share these transaction-scoped PostgreSQL locks.
    from codesense.db import engine
    group = {"audio/transcriptions": 1, "audio/speech": 2}.get(path, 0)
    while True:
        with engine.begin() as conn:
            for slot in range(4):
                if conn.scalar(text("SELECT pg_try_advisory_xact_lock(937521, :slot)"),
                               {"slot": group * 4 + slot}):
                    yield
                    return
        time.sleep(0.25)


def provider(path, **kwargs):
    if path == "audio/transcriptions":
        kwargs["data"] = {**kwargs["data"], "model": MODELS[path], "language": "auto"}
    else:
        model = (os.getenv("ZEHN_LLM_MODEL") or "glm-5.3-flash") if path == "chat/completions" else MODELS[path]
        body = {**kwargs["json"], "model": model}
        if path == "audio/speech":
            body.update(voice="default", response_format="mp3")
        kwargs["json"] = body

    for attempt in range(4):
        with service_slot(path):
            try:
                response = httpx.post(BASE + path, headers={"Authorization": "Bearer " + os.environ["ZEHN_API_KEY"]},
                                      timeout=600 if path == "chat/completions" else 90, **kwargs)
            except httpx.RequestError as exc:
                raise ProviderError(502, "Could not reach ZEHNMIND.") from exc
        if response.is_success:
            return response
        if response.status_code not in (503, 504) or attempt == 3:
            break
        time.sleep(2 ** attempt)

    status = response.status_code
    try:
        error = response.json().get("error", {})
    except ValueError:
        error = {}
    detail = {400: "Check the request field", 401: "Check the server's ZEHN_API_KEY",
              403: "Ask ZEHNMIND to check the project key's service scopes",
              404: "Check the configured model or voice", 413: "Reduce the request size",
              429: "Rate limit reached"}.get(status, "Service unavailable")
    retry = response.headers.get("Retry-After", "")
    if status == 429 and retry.isdecimal():
        detail += f". Retry after {retry} seconds"
    for field in ("code", "param"):
        if isinstance(error, dict) and error.get(field):
            detail += f" ({field}: {error[field]})"
    request_id = response.headers.get("X-Request-Id")
    if request_id:
        detail += f" [request ID {request_id}]"
    raise ProviderError(status if status in (413, 429) else 502,
                        f"ZEHNMIND {path} HTTP {status}: {detail}.",
                        headers={"Retry-After": retry} if status == 429 and retry.isdecimal() else None)
