import hashlib
import re
import zipfile
from urllib.parse import urlsplit
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, UploadFile

from codesense.api.dependencies import workspace
from codesense.indexing.snapshots import DOWNLOAD_BLOCK, MAX_DOWNLOAD, SOURCE_FORMAT
from codesense.integrations.objects import put_stream
from codesense.integrations.providers import configured, embedding_model
from codesense.services.jobs import enqueue, job

router = APIRouter()


@router.post("/repositories/archive", status_code=202)
def archive(file: UploadFile, semantic: bool = True, user=Depends(workspace)):
    # Starlette spools multipart files to disk. Hash and transfer the spool in blocks.
    digest = hashlib.sha256()
    size = 0
    while block := file.file.read(DOWNLOAD_BLOCK):
        size += len(block)
        if size > MAX_DOWNLOAD:
            raise HTTPException(413, "Repository ZIP exceeds 100 MB.")
        digest.update(block)
    if not zipfile.is_zipfile(file.file):
        raise HTTPException(422, "Invalid ZIP archive")
    file.file.seek(0)
    key = f"{user.namespace}/archives/{digest.hexdigest()}"
    put_stream(key, file.file)
    return enqueue("index", {
        "snapshot": key,
        "archive": True,
        "source_format": SOURCE_FORMAT,
        "embedding_model": embedding_model() if semantic and configured() else None,
    }, user)


def github_repository(value: str) -> str:
    value = value.strip()
    if value.startswith("https://"):
        address = urlsplit(value)
        if address.netloc.lower() != "github.com":
            raise HTTPException(422, "Use a repository URL on github.com.")
        value = address.path.removeprefix("/")
    repository = value.rstrip("/").removesuffix(".git")
    if not re.fullmatch(r"[a-zA-Z0-9_.-]+/[a-zA-Z0-9_.-]+", repository) or any(
        part in {".", ".."} for part in repository.split("/")
    ):
        raise HTTPException(
            422, "Paste the GitHub repository URL or enter owner/repository."
        )
    return repository


@router.post("/repositories/github", status_code=202)
def github(repository: str, ref: str = "HEAD", user=Depends(workspace)):
    repository = github_repository(repository)
    ref = ref.strip() or "HEAD"
    if not re.fullmatch(r"[\w.-]+(?:/[\w.-]+)*", ref) or any(
        part in {".", ".."} for part in ref.split("/")
    ):
        raise HTTPException(422, "Enter a branch name or commit SHA.")
    headers = {}
    from codesense.integrations.credentials import repository_token
    if token := repository_token(repository, user.actor):
        headers["Authorization"] = "Bearer " + token
    resolution = httpx.get(
        f"https://api.github.com/repos/{repository}/commits/{ref}",
        headers=headers,
        timeout=30,
    )
    if resolution.status_code == 404:
        raise HTTPException(
            404,
            "GitHub could not find this repository or branch. For a private repository, check the linked token’s access.",
        )
    if resolution.status_code in {403, 429}:
        raise HTTPException(
            503,
            "GitHub limited this request. Check the repository token permissions or try again later.",
        )
    if resolution.status_code != 200:
        raise HTTPException(502, "Could not resolve Git ref")
    sha = resolution.json()["sha"]
    return enqueue("index", {"remote":{"repository":repository,"sha":sha,"ref":ref},
                            "source_format":SOURCE_FORMAT,
                            "embedding_model":embedding_model() if configured() else None}, user)


@router.post("/repositories/{identifier}/refresh", status_code=202)
def refresh_snapshot(identifier: UUID, user=Depends(workspace)):
    source = job(identifier, user, "index")
    payload = source["payload"]
    remote = payload.get("remote")
    if not remote or payload.get("source_format") == SOURCE_FORMAT:
        return {"id": identifier, "status": source["status"]}
    refreshed = {**payload, "source_format": SOURCE_FORMAT}
    return enqueue("index", refreshed, user)


@router.get("/repositories")
def repositories(user=Depends(workspace)):
    from codesense.services.jobs import SCOPE
    from codesense.db import engine
    from sqlalchemy import text

    with engine.connect() as conn:
        return list(
            conn.execute(
                text(
                    """SELECT id,status,created_at,result->'chunks' AS chunks,
               payload->'remote'->>'repository' AS repository,
               (payload->'remote' IS NOT NULL AND
                COALESCE(payload->>'source_format', '') <> :source_format) AS needs_refresh,
               COALESCE(payload->'remote'->>'sha',split_part(payload->>'snapshot','/',3)) AS revision
               FROM service_jobs WHERE kind='index' AND """
                    + SCOPE
                    + " ORDER BY created_at DESC LIMIT 100"
                ),
                {**user.params, "source_format": str(SOURCE_FORMAT)},
            ).mappings()
        )
