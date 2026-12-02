import os

from fastapi import HTTPException
from sqlalchemy import text

from codesense.db import engine


def encryption_key():
    key = os.getenv("CODESENSE_CREDENTIAL_KEY", "")
    if len(key) < 32:
        raise HTTPException(503, "Configure a persistent CODESENSE_CREDENTIAL_KEY of at least 32 random characters.")
    return key


def repository_token(repository, actor):
    if not repository:
        return None
    with engine.connect() as conn:
        row = conn.execute(text("SELECT repository, secret FROM github_credentials WHERE user_id=:actor"),
                           {"actor": actor}).first()
        if row:
            if row.repository.casefold() != repository.casefold():
                return None
            return conn.scalar(text("SELECT pgp_sym_decrypt(:secret, :key)"),
                               {"secret": row.secret, "key": encryption_key()})
    if os.getenv("GITHUB_OWNER_ID") == actor.hex and repository == os.getenv("GITHUB_REPOSITORY"):
        return os.getenv("GITHUB_TOKEN") or None
    return None


def oauth_settings(provider):
    prefix = provider.upper() + "_OAUTH_"
    client_id = os.getenv(prefix + "CLIENT_ID", "")
    secret = os.getenv(prefix + "CLIENT_SECRET", "")
    with engine.connect() as conn:
        row = conn.execute(text("SELECT client_id,secret FROM oauth_settings WHERE provider=:provider"),
                           {"provider": provider}).first()
        if row:
            client_id = row.client_id
            secret = conn.scalar(text("SELECT pgp_sym_decrypt(:secret,:key)"),
                                 {"secret": row.secret, "key": encryption_key()}) if row.secret else ""
    return {"client_id": client_id, "client_secret": secret,
            "redirect_uri": os.getenv(prefix + "CALLBACK_URL") or f"http://localhost:8080/auth/{provider}/callback"}
