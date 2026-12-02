import os
import subprocess

from urllib.parse import urlsplit
from uuid import UUID

from botocore.exceptions import ClientError
from fastapi import Depends, FastAPI, HTTPException, UploadFile
from fastapi.responses import Response

from codesense.api.dependencies import authorize, owner, workspace
from codesense.integrations.objects import get, put, storage
from codesense.integrations.providers import answer, configured, provider
from codesense.services.jobs import job
from codesense.services.questions import discuss

app = FastAPI(title="CodeSense Voice")


from pydantic import BaseModel, Field


class SpokenText(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


def transcript_text(response):
    value = response.json().get("text")
    if not isinstance(value, str):
        raise HTTPException(502, "Transcription service returned an invalid response.")
    if not value.strip():
        raise HTTPException(422, "No speech recognized. Check the microphone level and hold the button while speaking.")
    return value.strip()


def transcribe(file: UploadFile):
    limit = 50 * 1024 * 1024 if os.getenv("ZEHN_API_KEY") else 8_000_000
    audio = file.file.read(limit + 1)
    if not audio:
        raise HTTPException(422, "Recording is empty")
    if len(audio) > limit:
        raise HTTPException(413, "Recording too large")
    response = provider(
        "audio/transcriptions",
        data={"model": "whisper-1"},
        files={"file": (file.filename, audio, file.content_type)},
    )
    return transcript_text(response)


@app.post("/transcriptions")
def transcription(file: UploadFile, user=Depends(workspace)):
    return {"transcript": transcribe(file)}


@app.post("/speech")
def speech(body: SpokenText, user=Depends(workspace)):
    audio = provider("audio/speech", json={
        "model": "tts-1", "voice": "alloy", "input": body.text,
    }).content
    return Response(audio, media_type="audio/mpeg")


@app.post("/reviews/{identifier}/discussion")
def discussion(identifier: UUID, body: SpokenText, user=Depends(workspace)):
    review = job(identifier, user, "review")
    return {"answer": discuss(body.text, review, user)}


@app.post("/reviews/{identifier}/question")
def question(identifier: UUID, file: UploadFile, user=Depends(workspace)):
    review = job(identifier, user, "review")
    transcript = transcribe(file)
    return {"transcript": transcript, "answer": discuss(transcript, review, user)}


@app.post("/reviews/{identifier}/briefing")
def briefing(identifier: UUID, user=Depends(workspace)):
    review = job(identifier, user, "review")
    if review["status"] != "done":
        raise HTTPException(409, "Review is not ready")
    key = f"{user.namespace}/briefings/{identifier}.mp3"
    try:
        return Response(get(key), media_type="audio/mpeg")
    except ClientError as exc:
        if exc.response["Error"]["Code"] != "NoSuchKey":
            raise
    result = review["result"]
    if configured():
        evidence = {
            "revision": result.get("revision"),
            "coverage": result.get("coverage"),
            "findings": result.get("findings", [])[:20],
            "tests": result.get("tests"),
            "suggestions": (result.get("suggestions") or "")[:8000],
        }
        summary = answer("Give a short spoken briefing of the findings.", evidence)
        audio = provider(
            "audio/speech",
            json={"model": "tts-1", "voice": "alloy", "input": summary[:4000]},
        ).content
    else:
        findings = result.get("findings", [])
        checks = result.get("tests", {}).get("status", "unavailable")
        summary = [f"Review complete. {len(findings)} findings. Sandbox tests: {checks}."]
        coverage = result.get("coverage")
        if coverage:
            summary.append(f"{coverage['reviewed']} text patches reviewed across {coverage['total']} changed files.")
        if checks == "blocked":
            summary.append("Test discovery could not import required modules.")
        for finding in findings[:3]:
            summary.append(f"{finding['path']}, line {finding['line']}. {finding['message']}")
        wave = subprocess.run(
            ["espeak-ng", "--stdout", "--stdin"], input=" ".join(summary)[:4000].encode(),
            capture_output=True, check=True, timeout=30,
        )
        audio = subprocess.run(
            ["lame", "--silent", "-", "-"], input=wave.stdout,
            capture_output=True, check=True, timeout=30,
        ).stdout
    put(key, audio)
    return Response(audio, media_type="audio/mpeg")



from asyncio import CancelledError, create_task, to_thread

from fastapi import WebSocket, WebSocketDisconnect
from fastapi.security import HTTPAuthorizationCredentials


@app.websocket("/reviews/{identifier}/live")
async def live(socket: WebSocket, identifier: UUID):
    await socket.accept()
    task = None
    try:
        from asyncio import wait_for

        token = await wait_for(socket.receive_text(), timeout=10)
        user = await to_thread(
            owner, HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)
        )
        project = socket.query_params.get("project")
        user = await to_thread(
            authorize, user, UUID(project) if project else None, True
        )
        review = await to_thread(job, identifier, user, "review")

        async def respond(recording):
            try:
                response = await to_thread(
                    provider,
                    "audio/transcriptions",
                    data={"model": "whisper-1"},
                    files={"file": ("question.webm", recording, "audio/webm")},
                )
                transcript = transcript_text(response)
                message = await to_thread(discuss, transcript, review, user)
                await socket.send_json({"transcript": transcript, "answer": message})
                speech = await to_thread(
                    provider,
                    "audio/speech",
                    json={"model": "tts-1", "voice": "alloy", "input": message[:4000]},
                )
                await socket.send_bytes(speech.content)
            except HTTPException as exc:
                await socket.send_json({"error": exc.detail})

        while True:
            event = await socket.receive()
            if event["type"] == "websocket.disconnect":
                break
            if task:
                task.cancel()
                try:
                    await task
                except CancelledError:
                    pass
            data = event.get("bytes")
            if data:
                if len(data) > 8_000_000:
                    await socket.close(code=1009)
                    break
                task = create_task(respond(data))
    except (HTTPException, TimeoutError, ValueError):
        await socket.close(code=1008)
    except WebSocketDisconnect:
        pass
    finally:
        if task:
            task.cancel()


@app.get("/reviews/{identifier}/briefing-url")
def briefing_url(identifier: UUID, user=Depends(workspace)):
    job(identifier, user, "review")
    key = f"{user.namespace}/briefings/{identifier}.mp3"
    client = storage()
    try:
        client.head_object(Bucket="codesense", Key=key)
    except ClientError as exc:
        if exc.response["ResponseMetadata"]["HTTPStatusCode"] == 404:
            raise HTTPException(404, "Generate the briefing first") from exc
        raise
    url = urlsplit(
        client.generate_presigned_url(
            "get_object", Params={"Bucket": "codesense", "Key": key}, ExpiresIn=120
        )
    )
    return {"url": url.path + "?" + url.query, "expires_in": 120}
