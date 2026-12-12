import hashlib
import hmac
import secrets
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from codesense.api.dependencies import owner
from sqlalchemy import text

from codesense.db import engine
from codesense.schemas.requests import Credentials

router = APIRouter()


def derive(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1).hex()


@router.post("/register", status_code=201)
def register(data: Credentials):
    salt = secrets.token_bytes(16)
    with engine.begin() as conn:
        uid = conn.scalar(
            text(
                "INSERT INTO users(id,email,password_hash) VALUES (:id,:email,:pw) ON CONFLICT(email) DO NOTHING RETURNING id"
            ),
            dict(
                id=uuid4(),
                email=data.email.lower(),
                pw=salt.hex() + "." + derive(data.password, salt),
            ),
        )
        if not uid:
            raise HTTPException(409, "Account already exists")
    return {"id": uid}


@router.post("/login")
def login(data: Credentials):
    with engine.begin() as conn:
        row = conn.execute(
            text("SELECT id,password_hash FROM users WHERE email=:email"),
            {"email": data.email.lower()},
        ).first()
        if not row or not row.password_hash:
            raise HTTPException(401, "Invalid credentials")
        salt, expected = row.password_hash.split(".")
        if not hmac.compare_digest(
            derive(data.password, bytes.fromhex(salt)), expected
        ):
            raise HTTPException(401, "Invalid credentials")
        return {"token": issue_session(conn, row.id)}


def issue_session(conn, user_id):
    token = secrets.token_urlsafe(32)
    conn.execute(
        text("INSERT INTO browser_sessions(digest,user_id) VALUES (:digest,:user)"),
        dict(digest=hashlib.sha256(token.encode()).hexdigest(), user=user_id),
    )
    return token


@router.get("/session")
def session(user=Depends(owner)):
    with engine.connect() as conn:
        return dict(
            conn.execute(
                text(
                    "SELECT id,email,github_id IS NOT NULL AS github_linked FROM users WHERE id=:id"
                ),
                {"id": user},
            )
            .mappings()
            .one()
        )


@router.post("/logout")
def logout(auth: HTTPAuthorizationCredentials = Depends(HTTPBearer())):
    with engine.begin() as conn:
        conn.execute(
            text("DELETE FROM browser_sessions WHERE digest=:digest"),
            {"digest": hashlib.sha256(auth.credentials.encode()).hexdigest()},
        )
    return {"signed_out": True}
