import hashlib
import json

from fastapi import APIRouter, Depends, HTTPException, UploadFile

from codesense.api.dependencies import workspace
from codesense.integrations.objects import put
from codesense.review.retrieval import standard_sections

router = APIRouter()


@router.post("/standards", status_code=201)
def upload_standard(file: UploadFile, user=Depends(workspace)):
    import io

    from pypdf import PdfReader

    data = file.file.read(2_000_001)
    if len(data) > 2_000_000:
        raise HTTPException(413, "Standard exceeds 2 MB")
    try:
        if (file.filename or "").lower().endswith(".pdf"):
            document = "\n".join(
                page.extract_text() or "" for page in PdfReader(io.BytesIO(data)).pages
            )
        else:
            document = data.decode()
    except Exception as exc:
        raise HTTPException(422, "Cannot extract document text") from exc
    digest = hashlib.sha256(data).hexdigest()
    put(f"{user.namespace}/standards/{digest}/source", data)
    put(f"{user.namespace}/standards/{digest}/text", document.encode())
    put(
        f"{user.namespace}/standards/{digest}/index",
        json.dumps(list(standard_sections(document, digest))).encode(),
    )
    return {"version": digest, "title": file.filename}


@router.get("/standards/{version}")
def read_standard(version: str, user=Depends(workspace)):
    import re

    from botocore.exceptions import ClientError
    from fastapi.responses import PlainTextResponse

    from codesense.integrations.objects import get

    if not re.fullmatch("[0-9a-f]{64}", version):
        raise HTTPException(404, "Invalid version")
    try:
        return PlainTextResponse(get(f"{user.namespace}/standards/{version}/text"))
    except ClientError as exc:
        if exc.response["Error"]["Code"] == "NoSuchKey":
            raise HTTPException(404, "Standard unavailable") from exc
        raise
