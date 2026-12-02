from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import text

from codesense.api.dependencies import owner
from codesense.db import engine

router = APIRouter()


class Project(BaseModel):
    name: str = Field(min_length=1, max_length=120)


class Member(BaseModel):
    email: str
    role: Literal["reviewer", "viewer"]


@router.post("/projects", status_code=201)
def create(data: Project, user=Depends(owner)):
    with engine.begin() as conn:
        identifier = conn.scalar(
            text(
                "INSERT INTO projects(id,name,owner_id) VALUES(:id,:name,:user) ON CONFLICT DO NOTHING RETURNING id"
            ),
            dict(id=uuid4(), name=data.name, user=user),
        )
        if not identifier:
            raise HTTPException(409, "Project already exists")
        conn.execute(
            text(
                "INSERT INTO project_members(project_id,user_id,role) VALUES(:id,:user,'owner')"
            ),
            dict(id=identifier, user=user),
        )
    return {"id": identifier}


@router.get("/projects")
def projects(user=Depends(owner)):
    with engine.connect() as conn:
        return list(
            conn.execute(
                text(
                    "SELECT p.id,p.name,m.role FROM projects p JOIN project_members m ON m.project_id=p.id WHERE m.user_id=:user ORDER BY p.name"
                ),
                dict(user=user),
            ).mappings()
        )


@router.put("/projects/{identifier}/members")
def assign(identifier: UUID, data: Member, user=Depends(owner)):
    with engine.begin() as conn:
        if (
            conn.scalar(
                text("SELECT owner_id FROM projects WHERE id=:id"), dict(id=identifier)
            )
            != user
        ):
            raise HTTPException(403, "Only the project owner may assign roles")
        member = conn.scalar(
            text("SELECT id FROM users WHERE email=:email"),
            dict(email=data.email.lower()),
        )
        if not member or member == user:
            raise HTTPException(422, "Select another registered account")
        conn.execute(
            text(
                "INSERT INTO project_members(project_id,user_id,role) VALUES(:id,:member,:role) ON CONFLICT(project_id,user_id) DO UPDATE SET role=EXCLUDED.role"
            ),
            dict(id=identifier, member=member, role=data.role),
        )
    return {"role": data.role}
