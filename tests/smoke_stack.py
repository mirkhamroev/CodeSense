"""Exercise the running stack with a seeded Python regression and blank provider keys."""

import io
import os
import secrets
import time
from uuid import uuid4
from zipfile import ZipFile

import httpx


def wait(client, response):
    response.raise_for_status()
    uri = "jobs/" + response.json()["id"]
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        record = client.get(uri).raise_for_status().json()
        if record["status"] == "failed":
            raise AssertionError(record["result"])
        if record["status"] == "done":
            return record
        time.sleep(0.5)
    raise TimeoutError(uri)


def main():
    account = {
        "email": f"{uuid4()}@example.test",
        "password": secrets.token_urlsafe(20),
    }
    with httpx.Client(
        base_url=os.getenv("CODESENSE_URL", "http://localhost:8080/api/"), timeout=30
    ) as client:
        client.post("register", json=account).raise_for_status()
        token = client.post("login", json=account).raise_for_status().json()["token"]
        client.headers["Authorization"] = "Bearer " + token
        data = io.BytesIO()
        with ZipFile(data, "w") as archive:
            archive.writestr("sample.py", "def broken(:\n")
        indexed = wait(
            client,
            client.post(
                "repositories/archive", files={"file": ("head.zip", data.getvalue())}
            ),
        )
        params = {
            "repository": indexed["id"],
            "diff": "--- /dev/null\n+++ b/sample.py\n@@ -0,0 +1 @@\n+def broken(:\n",
        }
        reviewed = wait(client, client.post("reviews", json=params))
        assert reviewed["result"]["syntax_findings"][0]["path"] == "sample.py"
        assert (
            reviewed["id"]
            == client.post("reviews", json=params).raise_for_status().json()["id"]
        )
        exported = wait(client, client.post(f"reviews/{reviewed['id']}/approve-export"))
        assert (
            client.get("exports/" + exported["id"]).raise_for_status().json()
            == reviewed["result"]
        )
        print(
            "PASS: account, archive, index, sandbox finding, repeat review, approval and export"
        )


if __name__ == "__main__":
    main()
