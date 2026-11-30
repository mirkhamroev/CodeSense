import hashlib
import hmac
import io
import json
import os
import re
import secrets
import zipfile
from uuid import UUID, uuid4

import httpx
from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import text

from codesense.runtime import answer, engine, enqueue, get, job, owner, put

router = APIRouter()


class Credentials(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=12, max_length=256)


def derive(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1).hex()


@router.post("/register", status_code=201)
def register(data: Credentials):
    salt = secrets.token_bytes(16)
    with engine.begin() as conn:
        uid = conn.scalar(text("INSERT INTO users(id,email,password_hash) VALUES (:id,:email,:pw) ON CONFLICT(email) DO NOTHING RETURNING id"), dict(id=uuid4(),email=data.email.lower(),pw=salt.hex()+"."+derive(data.password,salt)))
        if not uid:
            raise HTTPException(409, "Account already exists")
    return {"id": uid}


@router.post("/login")
def login(data: Credentials):
    with engine.begin() as conn:
        row = conn.execute(text("SELECT id,password_hash FROM users WHERE email=:email"), {"email":data.email.lower()}).first()
        if not row or not row.password_hash:
            raise HTTPException(401, "Invalid credentials")
        salt, expected = row.password_hash.split(".")
        if not hmac.compare_digest(derive(data.password,bytes.fromhex(salt)), expected):
            raise HTTPException(401, "Invalid credentials")
        token = secrets.token_urlsafe(32)
        conn.execute(text("INSERT INTO browser_sessions(digest,user_id) VALUES (:digest,:user)"),dict(digest=hashlib.sha256(token.encode()).hexdigest(),user=row.id))
    return {"token": token}


def snapshot(data, user, strip_root=False):
    files = {}
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = archive.infolist()
            if len(entries)>5000 or sum(e.file_size for e in entries)>32_000_000:
                raise HTTPException(413, "Archive exceeds index limits")
            for entry in entries:
                if entry.is_dir() or entry.file_size>250_000:
                    continue
                path = entry.filename.partition("/")[2] if strip_root else entry.filename
                if not path or path.startswith("/") or ".." in path.split("/") or ".git" in path.split("/"):
                    continue
                try:
                    content = archive.read(entry).decode()
                except UnicodeDecodeError:
                    continue
                if "\x00" not in content:
                    files[path] = content
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError) as exc:
        raise HTTPException(422, "Invalid ZIP archive") from exc
    key = f"{user}/snapshots/{uuid4()}"
    put(key,json.dumps(files).encode())
    return enqueue("index", {"snapshot":key}, user)


@router.post("/repositories/archive",status_code=202)
def archive(file: UploadFile, user=Depends(owner)):
    data = file.file.read(10_000_001)
    if len(data)>10_000_000:
        raise HTTPException(413,"Archive too large")
    return snapshot(data,user)


@router.post("/repositories/github",status_code=202)
def github(repository: str, ref: str, user=Depends(owner)):
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repository) or not re.fullmatch(r"[\w.-]+",ref):
        raise HTTPException(422,"Invalid repository or ref")
    headers = {}
    if repository == os.getenv("GITHUB_REPOSITORY") and user.hex == os.getenv("GITHUB_OWNER_ID") and (token := os.getenv("GITHUB_TOKEN")):
        headers["Authorization"] = "Bearer "+token
    with httpx.stream("GET",f"https://api.github.com/repos/{repository}/zipball/{ref}",headers=headers,follow_redirects=True,timeout=30) as response:
        if response.status_code!=200:
            raise HTTPException(502,"Repository fetch failed")
        data=bytearray()
        for chunk in response.iter_bytes():
            data.extend(chunk)
            if len(data)>10_000_000:
                raise HTTPException(413,"Archive too large")
    return snapshot(bytes(data),user,True)


class Review(BaseModel):
    repository: UUID
    diff: str = Field(min_length=1,max_length=200000)
    standards: str = Field(default="",max_length=16000)


@router.post("/reviews",status_code=202)
def review(data: Review,user=Depends(owner)):
    source=job(data.repository,user,"index")
    if source["status"]!="done":
        raise HTTPException(409,"Index is not ready")
    return enqueue("review",data.model_dump(mode="json"),user)


@router.get("/jobs/{identifier}")
def status(identifier: UUID,user=Depends(owner)):
    record=job(identifier,user)
    return {k:record[k] for k in ("id","kind","status","result","created_at")}


@router.post("/reviews/{identifier}/chat")
def chat(identifier: UUID,question: str,user=Depends(owner)):
    return {"answer":answer(question,job(identifier,user,"review")["result"])}


@router.post("/reviews/{identifier}/approve-export",status_code=202)
def approve(identifier: UUID,user=Depends(owner)):
    review=job(identifier,user,"review")
    if review["status"]!="done":
        raise HTTPException(409,"Review is not complete")
    return enqueue("export",{"review":str(identifier)},user)


@router.get("/exports/{identifier}")
def download(identifier: UUID,user=Depends(owner)):
    record=job(identifier,user,"export")
    if record["status"]!="done":
        raise HTTPException(409,"Export is not ready")
    return Response(get(record["result"]["key"]),media_type="application/json")
