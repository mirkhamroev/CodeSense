"""Stream pinned GitHub archives to disk and publish bounded source shards."""
import json
import os
import tempfile
import zipfile

import httpx
from fastapi import HTTPException

from codesense.integrations.credentials import repository_token
from codesense.integrations.objects import get, put, storage

SOURCE_FORMAT = 2
DOWNLOAD_BLOCK = 1024 * 1024
SHARD_BYTES = 2 * DOWNLOAD_BLOCK
MAX_DOWNLOAD = 100_000_000
MAX_SOURCE = 750_000_000
IGNORED = {".git", "node_modules", ".venv", "__pycache__", ".next", ".gradle"}


def github_snapshot(remote, prefix, actor):
    repository = remote["repository"]
    sha = remote["sha"]
    url = f"https://codeload.github.com/{repository}/zip/{sha}"
    headers = {}
    if token := repository_token(repository, actor):
        url = f"https://api.github.com/repos/{repository}/zipball/{sha}"
        headers["Authorization"] = "Bearer " + token
    with tempfile.TemporaryFile() as spool:
        with httpx.stream("GET", url, headers=headers, follow_redirects=True, timeout=60) as response:
            response.raise_for_status()
            for block in response.iter_bytes(DOWNLOAD_BLOCK):
                if spool.tell() + len(block) > MAX_DOWNLOAD:
                    raise HTTPException(413,"The compressed GitHub archive exceeds 100 MB.")
                spool.write(block)
        with zipfile.ZipFile(spool) as archive:
            return store_shards(archive,prefix)


def uploaded_snapshot(key, prefix):
    with tempfile.TemporaryFile() as spool:
        storage().download_fileobj("codesense", key, spool)
        try:
            with zipfile.ZipFile(spool) as archive:
                roots = {entry.filename.split("/", 1)[0] for entry in archive.infolist()}
                strip_root = len(roots) == 1 and all("/" in entry.filename for entry in archive.infolist())
                return store_shards(archive, prefix, strip_root)
        except (zipfile.BadZipFile, RuntimeError, NotImplementedError) as exc:
            raise HTTPException(422, "Invalid or unsupported ZIP archive") from exc


def store_shards(archive,prefix,strip_root=True):
    if len(archive.infolist()) > 200_000:
        raise HTTPException(413,"The repository exceeds 200,000 archive entries.")
    keys=[]
    files={}
    total=size=count=skipped=0
    def flush():
        key=f"{prefix}/source-{len(keys)}"
        put(key,json.dumps(files,ensure_ascii=False).encode())
        keys.append(key)
        files.clear()
    for entry in archive.infolist():
        if entry.is_dir():
            continue
        path=entry.filename.partition("/")[2] if strip_root else entry.filename
        parts=path.split("/")
        if parts[-1] == ".env" or parts[-1].startswith(".env."):
            skipped+=1
            continue
        if entry.file_size>1_000_000 or any(part in IGNORED or part in {"",".",".."} for part in parts):
            skipped+=1
            continue
        raw=archive.read(entry)
        try:
            if b"\x00" in raw:
                skipped+=1
                continue
            source=raw.decode()
        except UnicodeDecodeError:
            skipped+=1
            continue
        total+=len(raw)
        if total>MAX_SOURCE:
            raise HTTPException(413,"Indexable text exceeds the 750 MB expanded text limit.")
        files[path]=source
        size+=len(raw)+len(path)+32
        count+=1
        if size>=SHARD_BYTES:
            flush()
            size=0
    if files:
        flush()
    return {"source_parts":keys,"source_bytes":total,"files":count,"skipped_files":skipped}


def file_groups(record):
    result=record.get("result") or {}
    keys=result.get("source_parts")
    if keys is None:
        keys=[record["payload"]["snapshot"]]
    for key in keys:
        yield json.loads(get(key))


def source_files(record, paths=None):
    return {path:content for group in file_groups(record) for path,content in group.items()
            if paths is None or path in paths}


def indexed_entries(result):
    keys=result.get("index_parts")
    if keys is None:
        keys=[result["key"]]
    for key in keys:
        yield from json.loads(get(key))
