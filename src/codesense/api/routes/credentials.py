import os
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy import text

from codesense.api.dependencies import owner
from codesense.api.routes.repositories import github_repository
from codesense.db import engine
from codesense.integrations.credentials import encryption_key, oauth_settings

router = APIRouter(prefix="/account/settings")
Provider = Literal["github", "google"]


def is_admin(actor):
    return str(actor) == os.getenv("CODESENSE_ADMIN_USER_ID", "").lower()


def admin(actor=Depends(owner)):
    if not is_admin(actor):
        raise HTTPException(403, "Only the installation administrator can change sign-in settings.")
    return actor


class TokenSettings(BaseModel):
    repository: str = Field(min_length=1, max_length=255)
    token: SecretStr = Field(min_length=1, max_length=4096)


class OAuthSettings(BaseModel):
    client_id: str = Field(min_length=1, max_length=512)
    secret: SecretStr = Field(min_length=1, max_length=4096)


@router.get("")
def account_settings(actor=Depends(owner)):
    with engine.connect() as conn:
        repo = conn.scalar(text("SELECT repository FROM github_credentials WHERE user_id=:actor"), {"actor": actor})
        identities = conn.execute(text("SELECT github_id,google_id IS NOT NULL FROM users WHERE id=:actor"),
                                  {"actor": actor}).one()
    result = {"repository": repo, "github_id": identities[0], "google_linked": identities[1],
              "admin": is_admin(actor), "account_id": actor}
    if is_admin(actor):
        result["oauth"] = {}
        for provider in ("github", "google"):
            config = oauth_settings(provider)
            result["oauth"][provider] = {"client_id": config["client_id"], "configured": bool(config["client_secret"]), "redirect_uri": config["redirect_uri"]}
    return result


@router.put("/github-token")
def save_token(data: TokenSettings, actor=Depends(owner)):
    repo = github_repository(data.repository)
    with engine.begin() as conn:
        conn.execute(text("""INSERT INTO github_credentials VALUES (:actor,:repo,pgp_sym_encrypt(:secret,:key,'cipher-algo=aes256'))
            ON CONFLICT(user_id) DO UPDATE SET repository=excluded.repository,secret=excluded.secret"""),
            {"actor": actor, "repo": repo, "secret": data.token.get_secret_value(), "key": encryption_key()})
    return {"saved": True}


@router.delete("/github-token")
def remove_token(actor=Depends(owner)):
    with engine.begin() as conn:
        conn.execute(text("DELETE FROM github_credentials WHERE user_id=:actor"), {"actor": actor})
    return {"removed": True}


@router.put("/oauth/{provider}")
def save_oauth(provider: Provider, data: OAuthSettings, actor=Depends(admin)):
    with engine.begin() as conn:
        conn.execute(text("""INSERT INTO oauth_settings VALUES (:provider,:client,pgp_sym_encrypt(:secret,:key,'cipher-algo=aes256'))
            ON CONFLICT(provider) DO UPDATE SET client_id=excluded.client_id,secret=excluded.secret"""),
            {"provider": provider, "client": data.client_id, "secret": data.secret.get_secret_value(), "key": encryption_key()})
    return {"saved": True}


@router.delete("/oauth/{provider}")
def disable_oauth(provider: Provider, actor=Depends(admin)):
    with engine.begin() as conn:
        conn.execute(text("""INSERT INTO oauth_settings VALUES (:provider,'',''::bytea)
            ON CONFLICT(provider) DO UPDATE SET client_id='',secret=''::bytea"""), {"provider": provider})
    return {"disabled": True}
