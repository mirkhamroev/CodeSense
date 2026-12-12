import json
from uuid import UUID, uuid5

import redis
from fastapi import HTTPException
from sqlalchemy import text

from codesense.db import engine

SCOPE = "(project_id=CAST(:project AS uuid) OR (CAST(:project AS uuid) IS NULL AND project_id IS NULL AND owner_id=:user))"


def job(job_id: UUID, user, kind=None):
    with engine.connect() as conn:
        row = (
            conn.execute(
                text("SELECT * FROM service_jobs WHERE id=:id AND " + SCOPE),
                {"id": job_id, **user.params},
            )
            .mappings()
            .first()
        )
    if not row or (kind and row["kind"] != kind):
        raise HTTPException(404, "Job unavailable")
    return dict(row)


def enqueue(kind, payload, user):
    identifier = uuid5(user.namespace, kind + json.dumps(payload, sort_keys=True))
    with engine.begin() as conn:
        inserted = conn.execute(
            text(
                "INSERT INTO service_jobs(id,owner_id,project_id,kind,payload) VALUES (:id,:user,:project,:kind,CAST(:payload AS jsonb)) ON CONFLICT(id) DO NOTHING"
            ),
            dict(id=identifier, **user.params, kind=kind, payload=json.dumps(payload)),
        )
        if kind in {"index", "review"} and not inserted.rowcount:
            conn.execute(
                text("""UPDATE service_jobs
                        SET status='queued', attempts=0, available_at=now(), result='{}'::jsonb
                        WHERE id=:id AND (
                            status='failed' OR
                            (kind='index' AND status='done' AND result ? 'embedding_warning')
                        )"""),
                {"id": identifier},
            )
        if kind == "export":
            decision = conn.scalar(
                text("""INSERT INTO review_decisions(review_id,artifact,actor,decision)
                VALUES(:review,:artifact,:actor,'approved') ON CONFLICT(review_id,artifact)
                DO UPDATE SET decision=review_decisions.decision RETURNING decision"""),
                dict(
                    review=UUID(payload["review"]),
                    artifact=payload.get("artifact", "summary"),
                    actor=user.actor,
                ),
            )
            if decision == "rejected":
                raise HTTPException(
                    409, "This action was rejected for the reviewed revision"
                )
        if inserted.rowcount and kind == "export":
            conn.execute(
                text("""INSERT INTO audit_log(user_id,action,entity_type,entity_id,details)
                VALUES(:user,'approve_export','review',:review,CAST(:details AS jsonb))"""),
                dict(
                    user=user.actor,
                    review=UUID(payload["review"]),
                    details=json.dumps(
                        {
                            "export": str(identifier),
                            "artifact": payload.get("artifact", "summary"),
                        }
                    ),
                ),
            )
    try:
        broker().lpush(kind, "wake")
    except redis.RedisError:
        pass  # Workers also poll the durable queue.
    return {"id": identifier, "status": job(identifier, user)["status"]}


def broker():
    return redis.Redis(host="redis", socket_connect_timeout=1, socket_timeout=5)
