from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response

from codesense.api.dependencies import workspace
from codesense.integrations.objects import get
from codesense.services.jobs import enqueue, job

router = APIRouter()


@router.post("/reviews/{identifier}/approve-export", status_code=202)
def approve(identifier: UUID, user=Depends(workspace)):
    review = job(identifier, user, "review")
    if review["status"] != "done":
        raise HTTPException(409, "Review is not complete")
    return enqueue("export", {"review": str(identifier)}, user)


@router.get("/exports/{identifier}")
def download(identifier: UUID, user=Depends(workspace)):
    record = job(identifier, user, "export")
    if record["status"] != "done":
        raise HTTPException(409, "Export is not ready")
    if "key" not in record["result"]:
        return record["result"]
    return Response(
        get(record["result"]["key"]),
        media_type=record["result"].get("type", "application/json"),
    )


@router.post("/reviews/{identifier}/approve-patch", status_code=202)
def approve_patch(identifier: UUID, user=Depends(workspace)):
    record = job(identifier, user, "review")
    if not (record["result"] or {}).get("verified_patch"):
        raise HTTPException(409, "No verified patch for this review")
    return enqueue("export", {"review": str(identifier), "artifact": "patch"}, user)


@router.post("/reviews/{identifier}/approve-commit", status_code=202)
def approve_commit(identifier: UUID, user=Depends(workspace)):
    from codesense.integrations.github import linked

    record = job(identifier, user, "review")
    source = job(UUID(record["payload"]["repository"]), user, "index")
    remote = source["payload"].get("remote") or {}
    if not linked(remote.get("repository"), user.actor):
        raise HTTPException(403, "Configure a linked repository for Git export")
    if not (record["result"] or {}).get("verified_patch"):
        raise HTTPException(409, "No verified patch for this review")
    return enqueue("export", {"review": str(identifier), "artifact": "commit"}, user)


@router.get("/reviews/{identifier}/decisions")
def decisions(identifier: UUID, user=Depends(workspace)):
    from sqlalchemy import text
    from codesense.db import engine

    job(identifier, user, "review")
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT artifact,decision,decided_at FROM review_decisions WHERE review_id=:id"
            ),
            dict(id=identifier),
        ).mappings()
        return {
            **dict.fromkeys(("summary", "patch", "commit"), "pending"),
            **{row["artifact"]: row["decision"] for row in rows},
        }


@router.post("/reviews/{identifier}/reject/{artifact}")
def reject(identifier: UUID, artifact: str, user=Depends(workspace)):
    from sqlalchemy import text
    from codesense.db import engine

    record = job(identifier, user, "review")
    if artifact not in {"summary", "patch", "commit"} or record["status"] != "done":
        raise HTTPException(409, "Decision unavailable")
    with engine.begin() as conn:
        decision = conn.scalar(
            text("""INSERT INTO review_decisions(review_id,artifact,actor,decision)
            VALUES(:id,:artifact,:actor,'rejected') ON CONFLICT(review_id,artifact)
            DO UPDATE SET decision=review_decisions.decision RETURNING decision"""),
            dict(id=identifier, artifact=artifact, actor=user.actor),
        )
        if decision != "rejected":
            raise HTTPException(409, "Action already approved")
    return {"decision": decision}
