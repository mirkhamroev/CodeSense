import hashlib

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import text

from codesense.db import engine


def owner(auth: HTTPAuthorizationCredentials = Depends(HTTPBearer())):
    digest = hashlib.sha256(auth.credentials.encode()).hexdigest()
    with engine.connect() as conn:
        user = conn.scalar(
            text(
                "SELECT user_id FROM browser_sessions WHERE digest=:digest AND expires_at>now()"
            ),
            {"digest": digest},
        )
    if not user:
        raise HTTPException(401, "Session expired")
    return user


from dataclasses import dataclass
from uuid import UUID

from fastapi import Header, Request


@dataclass(frozen=True)
class Workspace:
    actor: UUID
    project: UUID | None = None

    @property
    def namespace(self):
        return self.project or self.actor

    @property
    def params(self):
        return {"user": self.actor, "project": self.project}


def authorize(actor, project, write):
    if project:
        with engine.connect() as conn:
            role = conn.scalar(
                text(
                    "SELECT role FROM project_members WHERE user_id=:actor AND project_id=:project"
                ),
                dict(actor=actor, project=project),
            )
        if not role or (write and role == "viewer"):
            raise HTTPException(403, "Project access denied")
    return Workspace(actor, project)


def workspace(
    request: Request,
    actor=Depends(owner),
    x_project_id: UUID | None = Header(default=None),
):
    return authorize(actor, x_project_id, request.method not in {"GET", "HEAD"})
