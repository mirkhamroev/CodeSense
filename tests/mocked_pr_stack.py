"""Run inside the API container. Isolate the fixture in a fresh PostgreSQL schema."""

import io
import json
import os
import secrets
import time
from contextlib import ExitStack
from unittest.mock import Mock, patch
from uuid import uuid4
from zipfile import ZipFile

import httpx
from sqlalchemy import create_engine, text


def scenario():
    from alembic import command
    from alembic.config import Config
    from fastapi.testclient import TestClient

    from codesense.main import app
    from codesense.services.voice import app as voice
    from codesense.workers.consumer import run_one

    command.upgrade(Config("alembic.ini"), "head")
    client = TestClient(app)
    account = {
        "email": f"{uuid4()}@example.test",
        "password": secrets.token_urlsafe(20),
    }
    client.post("/register", json=account).raise_for_status()
    token = client.post("/login", json=account).raise_for_status().json()["token"]
    client.headers["Authorization"] = "Bearer " + token
    data = io.BytesIO()
    with ZipFile(data, "w") as archive:
        archive.writestr("head/logic.py", "value = (\n")
    diff = "--- /dev/null\n+++ b/logic.py\n@@ -0,0 +1 @@\n+value = ("
    fix = "--- a/logic.py\n+++ b/logic.py\n@@ -1 +1 @@\n-value = (\n+value = 1"
    sha = "ab" * 20

    def github(req):
        if "/zipball/" in req.url.path:
            return httpx.Response(200, content=data.getvalue())
        if req.headers.get("accept") == "application/vnd.github.diff":
            return httpx.Response(200, text=diff)
        if req.url.path.endswith("/pulls"):
            return httpx.Response(200,json=[{"number":1,"title":"Repair syntax","user":{"login":"fixture"},"base":{"ref":"main"},"head":{"sha":sha,"label":"fixture:repair"},"draft":False,"state":"open","html_url":"https://github.com/fixture/demo/pull/1"}])
        if "/pulls/" in req.url.path:
            return httpx.Response(200, json={"head": {"sha": sha}})
        return httpx.Response(200, json={"sha": sha})

    def mock_model(path, **kwargs):
        response = Mock()
        if path == "embeddings":
            response.json.return_value = {"data": [{"embedding": [1.0] + [0.0] * 1535}]}
        elif path == "chat/completions":
            request = json.loads(kwargs["json"]["messages"][1]["content"])
            response.json.return_value = {
                "choices": [
                    {
                        "message": {
                            "content": fix
                            if "corrective" in request["question"]
                            else "See logic.py:1."
                        }
                    }
                ]
            }
        elif path == "audio/transcriptions":
            response.json.return_value = {"text": "Which line failed?"}
        else:
            response.content = b"test audio"
        return response

    from codesense.api.routes import repositories, reviews
    from codesense.indexing import snapshots

    with ExitStack() as stack:
        fake_http = Mock()
        fake = stack.enter_context(httpx.Client(transport=httpx.MockTransport(github)))
        fake_http.get = fake.get
        fake_http.stream = fake.stream
        fake_http.Client = lambda **kwargs: httpx.Client(
            transport=httpx.MockTransport(github), **kwargs
        )
        for module in (repositories, reviews,snapshots):
            stack.enter_context(patch.object(module, "httpx", fake_http))
        for name in (
            "integrations.providers.provider",
            "integrations.embeddings.provider",
            "services.voice.provider",
        ):
            stack.enter_context(patch("codesense." + name, side_effect=mock_model))
        for name in (
            "indexing.build.configured",
            "review.workflow.configured",
            "api.routes.repositories.configured",
        ):
            stack.enter_context(patch("codesense." + name, return_value=True))
        index = (
            client.post(
                "/repositories/github",
                params=dict(repository="fixture/demo", ref="main"),
            )
            .raise_for_status()
            .json()["id"]
        )
        assert run_one("index")
        listed=client.get(f"/repositories/{index}/pull-requests").raise_for_status().json()
        assert listed["items"][0]["head"]==sha and not listed["next"]
        assert client.get(f"/repositories/{index}/pull-requests/1/diff").raise_for_status().json()["diff"]==diff
        rid = (
            client.post(f"/repositories/{index}/pull-requests/1/reviews")
            .raise_for_status()
            .json()["id"]
        )
        assert run_one("review")
        result = client.get("/jobs/" + rid).json()["result"]
        assert result.get("verified_patch") == fix, result
        assert not run_one("export")
        assert client.get(f"/reviews/{rid}/decisions").json()["patch"] == "pending"
        client.post(f"/reviews/{rid}/reject/summary").raise_for_status()
        assert client.post(f"/reviews/{rid}/approve-export").status_code == 409
        assert not run_one("export")
        approval = (
            client.post(f"/reviews/{rid}/approve-patch").raise_for_status().json()
        )
        assert run_one("export")
        assert client.get("/exports/" + approval["id"]).raise_for_status().text == fix
        times = []
        with TestClient(voice).websocket_connect(f"/reviews/{rid}/live") as socket:
            socket.send_text(token)
            for _ in range(5):
                start = time.monotonic()
                socket.send_bytes(b"fixture recording")
                assert socket.receive_json()["answer"] == "See logic.py:1."
                assert socket.receive_bytes() == b"test audio"
                times.append((time.monotonic() - start) * 1000)
        print(
            "PASS: mocked GitHub PR, hybrid retrieval, sandbox repair, approval, export and voice"
        )
        print("Median mock voice turn (5 turns, ms):", round(sorted(times)[2], 2))


if __name__ == "__main__":
    database = create_engine(os.environ["DATABASE_URL"])
    schema = "acceptance_" + uuid4().hex
    with database.begin() as conn:
        conn.execute(text("CREATE SCHEMA " + schema))
    os.environ["PGOPTIONS"] = "-c search_path=" + schema
    try:
        scenario()
    finally:
        with database.begin() as conn:
            conn.execute(text("DROP SCHEMA " + schema + " CASCADE"))
        database.dispose()
