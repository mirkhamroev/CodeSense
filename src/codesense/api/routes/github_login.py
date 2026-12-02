import os
from uuid import uuid4

import httpx
from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from codesense.api.dependencies import owner
from codesense.api.routes.accounts import issue_session
from codesense.db import engine
from codesense.integrations.credentials import oauth_settings

router = APIRouter()


def settings():
    return oauth_settings("github")


@router.get("/auth/github/config")
def config():
    client = settings()
    return {
        "enabled": bool(client["client_id"] and client["client_secret"]),
        "client_id": client["client_id"],
        "redirect_uri": client["redirect_uri"],
    }


class Exchange(BaseModel):
    code: str = Field(min_length=1, max_length=512)
    verifier: str = Field(pattern=r"^[A-Za-z0-9._~-]{43,128}$")


def github_identity(exchange):
    params = settings()
    if not params["client_id"] or not params["client_secret"]:
        raise HTTPException(503, "GitHub sign-in needs an OAuth client ID and secret.")
    try:
        with httpx.Client(timeout=15, headers={"Accept": "application/json"}) as client:
            result = client.post(
                "https://github.com/login/oauth/access_token",
                data={
                    **params,
                    "code": exchange.code,
                    "code_verifier": exchange.verifier,
                },
            )
            result.raise_for_status()
            token = result.json().get("access_token")
            if not token:
                raise HTTPException(
                    401, "GitHub authorization expired. Start sign-in again."
                )
            headers = {"Authorization": "Bearer " + token}
            identity = (
                client.get("https://api.github.com/user", headers=headers)
                .raise_for_status()
                .json()
            )
            emails = (
                client.get("https://api.github.com/user/emails", headers=headers)
                .raise_for_status()
                .json()
            )
    except httpx.HTTPError as exc:
        raise HTTPException(
            502, "Could not verify your account with GitHub. Try again."
        ) from exc
    email = next(
        (e["email"].lower() for e in emails if e["primary"] and e["verified"]), None
    )
    if not email:
        raise HTTPException(422, "Verify your primary email on GitHub and try again.")
    return identity["id"], email


@router.post("/auth/github/exchange")
def exchange(
    data: Exchange,
    auth: HTTPAuthorizationCredentials | None = Depends(HTTPBearer(auto_error=False)),
):
    actor = owner(auth) if auth else None
    github_id, email = github_identity(data)
    return identity_session("github", github_id, email, actor)


@router.get("/auth/google/config")
def google_config():
    params = oauth_settings("google")
    return {"enabled": bool(params["client_id"] and params["client_secret"]),
            "client_id": params["client_id"], "redirect_uri": params["redirect_uri"]}


@router.post("/auth/google/exchange")
def google_exchange(data: Exchange, auth: HTTPAuthorizationCredentials | None = Depends(HTTPBearer(auto_error=False))):
    actor = owner(auth) if auth else None
    params = oauth_settings("google")
    if not params["client_id"] or not params["client_secret"]:
        raise HTTPException(503, "Google sign-in is not configured.")
    try:
        with httpx.Client(timeout=15) as client:
            response = client.post("https://oauth2.googleapis.com/token", data={
                **params, "code": data.code, "code_verifier": data.verifier,
                "grant_type": "authorization_code"}).raise_for_status()
            token = response.json()["access_token"]
            identity = client.get("https://openidconnect.googleapis.com/v1/userinfo",
                                  headers={"Authorization": "Bearer " + token}).raise_for_status().json()
    except (httpx.HTTPError, KeyError, ValueError) as exc:
        raise HTTPException(401, "Google could not verify the login. Start sign-in again.") from exc
    if identity.get("email_verified") is not True or not identity.get("email") or not identity.get("sub"):
        raise HTTPException(401, "Google sign-in requires a verified email.")
    return identity_session("google", identity["sub"], identity["email"].lower(), actor)


def identity_session(provider, identity_id, email, actor):
    column = {"github": "github_id", "google": "google_id"}[provider]
    label = {"github": "GitHub", "google": "Google"}[provider]
    try:
        with engine.begin() as conn:
            uid = conn.scalar(
                text(f"SELECT id FROM users WHERE {column}=:github"),
                {"github": identity_id},
            )
            if actor:
                if uid and uid != actor:
                    raise HTTPException(
                        409, f"This {label} identity already belongs to another account."
                    )
                uid = conn.scalar(
                    text(f"""UPDATE users SET {column}=:github WHERE id=:actor AND email=:email
                    AND ({column} IS NULL OR {column}=:github) RETURNING id"""),
                    dict(actor=actor, email=email, github=identity_id),
                )
                if not uid:
                    raise HTTPException(
                        409,
                        f"Use the {label} account with the same verified email as your CodeSense account.",
                    )
            elif not uid:
                uid = conn.scalar(
                    text(f"""INSERT INTO users(id,email,{column}) VALUES(:id,:email,:github)
                    ON CONFLICT DO NOTHING RETURNING id"""),
                    dict(id=uuid4(), email=email, github=identity_id),
                )
                if not uid:
                    uid = conn.scalar(
                        text(f"SELECT id FROM users WHERE {column}=:github"),
                        {"github": identity_id},
                    )
                if not uid:
                    raise HTTPException(
                        409,
                        f"Sign in to your existing CodeSense account, then choose Link {label}.",
                    )
            return {"token": issue_session(conn, uid)}
    except IntegrityError as exc:
        raise HTTPException(409, f"{label} identity is already linked.") from exc
