import json
import logging
import sys
import time
from uuid import UUID

import httpx
from sqlalchemy import text

from fastapi import HTTPException
from codesense.indexing.build import build_index
from codesense.indexing.snapshots import source_files
from codesense.api.dependencies import Workspace
from codesense.db import engine
from codesense.integrations.objects import put
from codesense.integrations.zehn import ProviderError
from codesense.services.jobs import broker, job


def process(kind, identifier, user, payload):
    if kind == "index":
        return build_index(identifier,user,payload)
    if kind == "export":
        review = job(UUID(payload["review"]), user, "review")
        if payload.get("artifact") == "commit":
            from codesense.integrations.github import export_commit

            source = job(UUID(review["payload"]["repository"]), user, "index")
            return export_commit(
                identifier, user.actor, source, review["result"]["verified_patch"]
            )
        if payload.get("artifact") == "patch":
            key = f"{user.namespace}/exports/{identifier}.patch"
            put(key, review["result"]["verified_patch"].encode())
            return {"key": key, "type": "text/x-diff"}
        key = f"{user.namespace}/exports/{identifier}.json"
        put(key, json.dumps(review["result"]).encode())
        return {"key": key}
    repo = job(UUID(payload["repository"]), user, "index")
    files = None
    if repo["result"].get("source_bytes",0)<=40_000_000:
        files=source_files(repo)
        if len(json.dumps(files).encode())>40_000_000:
            files=None
    from codesense.review.workflow import review_graph

    return review_graph(identifier, payload, repo, files)


def run_one(kind):
    # The transaction holds the row lock. Disconnect rolls back the claim.
    with engine.connect() as conn:
        row = (
            conn.execute(
                text("""SELECT * FROM service_jobs WHERE kind=:kind AND status='queued'
            AND available_at<=now() ORDER BY created_at LIMIT 1 FOR NO KEY UPDATE SKIP LOCKED"""),
                {"kind": kind},
            )
            .mappings()
            .first()
        )
        if not row:
            return False
        try:
            result = process(
                kind,
                row["id"],
                Workspace(row["owner_id"], row["project_id"]),
                row["payload"],
            )
            if result.get("embedding_warning"):
                logging.warning("Index %s completed with keyword search: %s",row["id"],result["embedding_warning"])
            status = "done"
        except Exception as exc:
            detail=exc.detail if isinstance(exc,HTTPException) else type(exc).__name__
            if isinstance(exc,httpx.HTTPStatusError):
                detail=f"{exc.request.url.host} returned HTTP {exc.response.status_code}"
            logging.warning("%s job %s failed: %s",kind,row["id"],detail)
            status = "failed" if row["attempts"] >= 2 or isinstance(exc, ProviderError) or (isinstance(exc, HTTPException) and exc.status_code == 429) else "queued"
            result = {"error": detail}
        conn.execute(
            text("""UPDATE service_jobs SET status=:status,result=CAST(:result AS jsonb),
            attempts=attempts+1,available_at=now()+interval '5 seconds' WHERE id=:id"""),
            dict(status=status, result=json.dumps(result), id=row["id"]),
        )
        conn.commit()
        return True


if __name__ == "__main__":
    kind = sys.argv[1]
    while True:
        try:
            if not run_one(kind):
                broker().blpop(kind, timeout=2)
        except Exception:
            logging.exception("Worker unavailable")
            time.sleep(3)
