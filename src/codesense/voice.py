from uuid import UUID
from fastapi import Depends, FastAPI, HTTPException, UploadFile
from fastapi.responses import Response
from codesense.runtime import answer, job, owner, provider

app=FastAPI(title="CodeSense Voice")


@app.post("/reviews/{identifier}/question")
def question(identifier: UUID,file: UploadFile,user=Depends(owner)):
    review=job(identifier,user,"review")
    audio=file.file.read(8_000_001)
    if len(audio)>8_000_000:
        raise HTTPException(413,"Recording too large")
    transcript=provider("audio/transcriptions",data={"model":"whisper-1"},files={"file":(file.filename,audio,file.content_type)}).json()["text"]
    return {"transcript":transcript,"answer":answer(transcript,review["result"])}


@app.post("/reviews/{identifier}/briefing")
def briefing(identifier: UUID,user=Depends(owner)):
    review=job(identifier,user,"review")
    if review["status"]!="done":
        raise HTTPException(409,"Review is not ready")
    summary=answer("Give a short spoken briefing of the findings.",review["result"])
    audio=provider("audio/speech",json={"model":"tts-1","voice":"alloy","input":summary[:4000]})
    return Response(audio.content,media_type="audio/mpeg")
