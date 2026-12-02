import json
import os
from uuid import UUID

from contextlib import contextmanager

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Response
from fastapi.responses import PlainTextResponse
from sqlalchemy import text
from pydantic import BaseModel,Field

from codesense.api.dependencies import workspace
from codesense.db import engine
from codesense.indexing.snapshots import source_files
from codesense.integrations.objects import get
from codesense.review.diffs import parse, validate_head
from codesense.review.report import format_report
from codesense.schemas.requests import MAX_UPLOADED_DIFF_BYTES, Review
from codesense.services.jobs import SCOPE, enqueue, job
from codesense.services.questions import discuss

router = APIRouter()


@router.post("/reviews", status_code=202)
def review(data: Review, user=Depends(workspace)):
    if len(data.diff.encode()) > MAX_UPLOADED_DIFF_BYTES:
        raise HTTPException(413, "The uploaded diff exceeds 4 MB. Upload a smaller file diff.")
    source = job(data.repository, user, "index")
    if source["status"] != "done":
        raise HTTPException(409, "Index is not ready")
    try:
        changes=parse(data.diff)
        paths={change[side] for change in changes for side in ("old","new")}
        validate_head(changes,source_files(source, paths))
    except ValueError as exc:
        revision = (source["payload"].get("remote") or {}).get("sha", "")[:8]
        hint = (f" Selected snapshot {revision or data.repository}. Import the exact PR head commit, or select the PR under Pull requests to index its head automatically."
                if "snapshot" in str(exc) else " Upload a complete unified diff containing file headers and @@ change lines.")
        raise HTTPException(422, str(exc) + "." + hint) from exc
    payload = data.model_dump(mode="json")
    return enqueue_review(payload, data, user)


def enqueue_review(payload, data, user):
    payload["sandbox_version"] = 2
    if data.standard_version:
        from botocore.exceptions import ClientError

        try:
            from codesense.review.retrieval import rank, standard_sections

            prefix = f"{user.namespace}/standards/{data.standard_version}"
            try:
                sections = json.loads(get(prefix + "/index"))
            except ClientError as exc:
                if exc.response["Error"]["Code"] != "NoSuchKey":
                    raise
                sections = list(
                    standard_sections(
                        get(prefix + "/text").decode(), data.standard_version
                    )
                )
            baseline, selected = rank(payload["diff"], sections)
            payload.update(standard_context=selected, standard_baseline=baseline)
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "NoSuchKey":
                raise HTTPException(404, "Standard version unavailable") from exc
            raise
    return enqueue("review", payload, user)


@router.get("/jobs/{identifier}")
def status(identifier: UUID, user=Depends(workspace)):
    record = job(identifier, user)
    return {k: record[k] for k in ("id", "kind", "status", "result", "created_at")}


@router.get("/jobs/{identifier}/report", response_class=PlainTextResponse)
def review_report(identifier: UUID, user=Depends(workspace)):
    record = job(identifier, user, "review")
    if record["status"] != "done":
        raise HTTPException(409, "The report is available after the review completes.")
    return PlainTextResponse(format_report(record), headers={"Cache-Control": "no-store"})


@router.post("/reviews/{identifier}/chat")
def chat(identifier: UUID, question: str, user=Depends(workspace)):
    return {"answer": discuss(question, job(identifier, user, "review"), user)}


@router.get("/reviews")
def history(response: Response, page: int = Query(default=1, ge=1, le=1_000_000), user=Depends(workspace)):
    page_size = 15
    with engine.connect() as conn:
        records = conn.execute(
            text(
                """SELECT id, status, created_at, result->>'revision' AS revision,
                   payload->>'repository' AS snapshot,
                   (SELECT source.payload->'remote'->>'repository' FROM service_jobs source
                    WHERE source.id = (service_jobs.payload->>'repository')::uuid) AS repository
                   FROM service_jobs WHERE kind='review' AND """
                + SCOPE
                + " ORDER BY created_at DESC, id DESC LIMIT :limit OFFSET :offset"
            ),
            {**user.params, "limit": page_size + 1, "offset": (page - 1) * page_size},
        ).mappings().all()
    response.headers["X-Has-More"] = str(len(records) > page_size).lower()
    return records[:page_size]


@router.post("/reviews/{identifier}/feedback", status_code=201)
def feedback(identifier: UUID, verdict: str, user=Depends(workspace)):
    if verdict not in {"valid", "false_positive", "duplicate"}:
        raise HTTPException(422, "Unknown verdict")
    job(identifier, user, "review")
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO audit_log(user_id,action,entity_type,entity_id,details) VALUES(:user,'feedback','review',:id,CAST(:data AS jsonb))"
            ),
            dict(user=user.actor, id=identifier, data=json.dumps({"verdict": verdict})),
        )
    return {"verdict": verdict}


class PullGuidance(BaseModel):
    standards:str=Field(default="",max_length=16000)
    standard_version:str|None=Field(default=None,pattern=r"^[0-9a-f]{64}$")


@router.post(
    "/repositories/{identifier}/pull-requests/{number}/reviews", status_code=202
)
def review_pull_request(identifier: UUID, number: int, user=Depends(workspace), guidance:PullGuidance|None=None):
    from codesense.integrations.credentials import repository_token

    source = job(identifier, user, "index")
    remote = source["payload"].get("remote")
    if not remote:
        raise HTTPException(
            409, "Import the GitHub PR head before submitting the review"
        )
    repository = remote["repository"]
    headers = {}
    if token := repository_token(repository, user.actor):
        headers["Authorization"] = "Bearer " + token
    url = f"https://api.github.com/repos/{repository}/pulls/{number}"
    with httpx.Client(headers=headers, timeout=30) as client:
        pr = client.get(url)
        if pr.status_code != 200:
            raise HTTPException(502, "PR fetch failed")
        if pr.json()["head"]["sha"] != remote["sha"]:
            raise HTTPException(409, "Index the current PR head")
        with client.stream(
            "GET", url, headers={"Accept": "application/vnd.github.diff"}
        ) as response:
            if response.status_code == 406:
                return review_files(client, url, pr.json(), source, user, guidance)
            if response.status_code != 200:
                raise HTTPException(502, "PR diff fetch failed")
            diff = bytearray()
            for chunk in response.iter_bytes():
                diff.extend(chunk)
                if len(diff) > 200000:
                    return review_files(client, url, pr.json(), source, user, guidance)
    return review(Review(repository=identifier, diff=diff.decode(), **(guidance.model_dump() if guidance else {})), user)


def file_diff(file):
    path = file["filename"]
    old = "/dev/null" if file["status"] == "added" else "a/" + file.get("previous_filename", path)
    new = "/dev/null" if file["status"] == "removed" else "b/" + path
    patch = file.get("patch")
    if patch:
        lines = patch.split("\n")
        if sum(line.startswith("+") for line in lines) != file["additions"] or sum(
            line.startswith("-") for line in lines
        ) != file["deletions"]:
            return None
    return f"--- {old}\n+++ {new}\n{patch}" if patch else None


def review_files(client, url, pr, source, user, guidance):
    # GitHub returns at most 3,000 changed files through this endpoint.
    count = pr["changed_files"]
    if count > 3000:
        raise HTTPException(413, "Choose an individual file for pull requests over 3,000 files.")
    patches, omitted = [], []
    size = seen = empty = 0
    for page in range(1, (count + 99) // 100 + 1):
        response = client.get(url + "/files", params={"per_page": 100, "page": page})
        if response.status_code != 200:
            raise HTTPException(502, f"GitHub returned HTTP {response.status_code} while reading PR files.")
        files = response.json()
        seen += len(files)
        paths = {file["filename"] for file in files}
        snapshot = source_files(source, paths)
        for file in files:
            path = file["filename"]
            diff = file_diff(file)
            if not diff and file["changes"] == 0 and snapshot.get(path) == "":
                empty += 1
                continue
            if not diff:
                omitted.append(path)
                continue
            try:
                validate_head(parse(diff), snapshot)
            except ValueError:
                omitted.append(path)
                continue
            size += len(diff.encode()) + 1
            if size > 4_000_000:
                raise HTTPException(413, "This pull request exceeds 4 MB of text patches. Select a file to review.")
            patches.append(diff)
    current = client.get(url)
    if current.status_code != 200:
        raise HTTPException(502, "GitHub could not verify the current pull request revision.")
    if seen != count or any(current.json()[side]["sha"] != pr[side]["sha"] for side in ("head", "base")):
        raise HTTPException(409, "The pull request changed. Refresh the pull request and retry.")
    if not patches:
        raise HTTPException(422, "No text patches could be verified against the indexed head.")
    guidance = guidance or PullGuidance()
    coverage = {"total": count, "reviewed": len(patches), "empty": empty, "omitted": omitted}
    payload = dict(repository=str(source["id"]), diff="\n".join(patches), coverage=coverage, **guidance.model_dump())
    return enqueue_review(payload, guidance, user)


def pull_source(identifier,user):
    from codesense.integrations.credentials import repository_token
    remote=job(identifier,user,"index")["payload"].get("remote")
    if not remote:
        raise HTTPException(422,"Select a GitHub repository to browse pull requests.")
    name=remote["repository"]
    headers={"Authorization":"Bearer "+token} if (token := repository_token(name,user.actor)) else {}
    return f"https://api.github.com/repos/{name}/pulls",headers


@contextmanager
def github_connection():
    try:
        yield
    except httpx.RequestError as exc:
        raise HTTPException(502, "Could not reach GitHub. Check connectivity and try again shortly.") from exc


def check_pull_response(response, operation):
    if response.status_code == 429 or (response.status_code == 403 and (
        response.headers.get("x-ratelimit-remaining") == "0" or "retry-after" in response.headers
        or "rate limit" in response.text.lower()
    )):
        from datetime import datetime, timezone

        retry = response.headers.get("retry-after", "")
        reset = response.headers.get("x-ratelimit-reset", "")
        advice = "Wait a few minutes before refreshing."
        if retry.isdecimal():
            advice = f"Try again in {retry} seconds."
        elif reset.isdecimal() and response.headers.get("x-ratelimit-remaining") == "0":
            when = datetime.fromtimestamp(int(reset), timezone.utc)
            advice = f"Try again after {when:%H:%M UTC}."
        raise HTTPException(429, f"GitHub temporarily limited pull request requests. {advice}")
    if response.status_code in (401, 403, 404):
        raise HTTPException(502, "GitHub could not grant access to this repository. Check the repository name and the token’s pull request read permission.")
    if response.status_code!=200:
        raise HTTPException(502,f"GitHub returned HTTP {response.status_code} while {operation}.")


@router.get("/repositories/{identifier}/pull-requests")
def pulls(identifier:UUID,page:int=1,state:str="open",user=Depends(workspace)):
    if page<1 or state not in {"open","closed","all"}:
        raise HTTPException(422,"Invalid pull request filter")
    url,headers=pull_source(identifier,user)
    with github_connection():
        response=httpx.get(url,headers=headers,params={"state":state,"page":page,"per_page":20,"sort":"updated","direction":"desc"},timeout=30)
    check_pull_response(response, "listing pull requests")
    return {"next":"next" in response.links,"items":[{"number":p["number"],"title":p["title"],"author":(p["user"] or {}).get("login","unknown"),"head":p["head"]["sha"],"branch":p["head"]["label"],"base":p["base"]["ref"],"draft":p["draft"],"state":p["state"],"url":p["html_url"]} for p in response.json()]}


@router.get("/repositories/{identifier}/pull-requests/{number}/diff")
def pull_diff(identifier:UUID,number:int,user=Depends(workspace)):
    url,headers=pull_source(identifier,user)
    with github_connection(), httpx.stream("GET",f"{url}/{number}",headers={**headers,"Accept":"application/vnd.github.diff"},timeout=30) as response:
        if response.status_code == 406:
            return {"file_selection": True}
        if response.status_code!=200:
            response.read()
            check_pull_response(response, "fetching the diff")
        data=bytearray()
        for block in response.iter_bytes():
            data.extend(block)
            if len(data) > 200000:
                return {"file_selection": True}
    return {"diff":data.decode()}

@router.get("/repositories/{identifier}/pull-requests/{number}/files")
def pull_files(identifier: UUID, number: int, page: int = 1, user=Depends(workspace)):
    if page < 1:
        raise HTTPException(422, "Invalid file page")
    url, headers = pull_source(identifier, user)
    with github_connection():
        response = httpx.get(
            f"{url}/{number}/files", headers=headers, params={"page": page, "per_page": 20}, timeout=30
        )
    if response.status_code != 200:
        check_pull_response(response, "listing changed files")
    items = []
    for file in response.json():
        path = file["filename"]
        diff = file_diff(file)
        if diff and len(diff.encode()) > 200000:
            diff = None
        items.append({"path": path, "diff": diff})
    return {"items": items, "next": "next" in response.links}
