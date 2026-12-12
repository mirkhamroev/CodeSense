"""Check real workspace isolation, immutable snapshots and approval permissions."""

import io
import secrets
import uuid
import zipfile
import httpx
from smoke_stack import wait


def account(client):
    email = f"{uuid.uuid4()}@example.test"
    data = dict(email=email, password=secrets.token_urlsafe(24))
    client.post("register", json=data).raise_for_status()
    client.headers["Authorization"] = (
        "Bearer " + client.post("login", json=data).raise_for_status().json()["token"]
    )
    return email


def main():
    with (
        httpx.Client(base_url="http://localhost:8080/api/", timeout=30) as owner,
        httpx.Client(base_url=owner.base_url) as member,
    ):
        account(owner)
        email = account(member)
        project = (
            owner.post("projects", json={"name": "Review team"})
            .raise_for_status()
            .json()["id"]
        )
        owner.headers["X-Project-ID"] = project
        member.headers["X-Project-ID"] = project
        assert member.get("reviews").status_code == 403
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as archive:
            archive.writestr("app.py", "print(1)\n")
        upload = {"file": ("head.zip", data.getvalue())}
        index = wait(owner, owner.post("repositories/archive", files=upload))
        assert (
            owner.post("repositories/archive", files=upload).json()["id"] == index["id"]
        )
        version = (
            owner.post(
                "standards",
                files={"file": ("style.md", b"Do not use print in application code.")},
            )
            .raise_for_status()
            .json()["version"]
        )
        diff = "--- /dev/null\n+++ b/app.py\n@@ -0,0 +1 @@\n+print(1)\n"
        review = wait(
            owner,
            owner.post(
                "reviews",
                json=dict(repository=index["id"], diff=diff, standard_version=version),
            ),
        )
        finding = review["result"]["findings"][0]
        assert finding["line"] == 1 and finding["citation"]["version"] == version
        owner.put(
            f"projects/{project}/members", json=dict(email=email, role="viewer")
        ).raise_for_status()
        assert member.get("jobs/" + review["id"]).status_code == 200
        uri = f"reviews/{review['id']}/approve-export"
        assert member.post(uri).status_code == 403
        member.headers.pop("X-Project-ID")
        assert member.get("jobs/" + review["id"]).status_code == 404
        assert member.get("standards/" + version).status_code == 404
        member.headers["X-Project-ID"] = project
        owner.put(
            f"projects/{project}/members", json=dict(email=email, role="reviewer")
        ).raise_for_status()
        export = wait(member, member.post(uri))
        member.get("exports/" + export["id"]).raise_for_status()
        print(
            "PASS: membership, private isolation, role change, stable index, cited standard and shared approved export"
        )


if __name__ == "__main__":
    main()
