"""Adapt Gemini responses to the shared review, indexing and audio interfaces."""
import base64
import io
import wave
import os
import subprocess

import httpx
from fastapi import HTTPException

EMBEDDING = "gemini-embedding-001"
FLASH = "gemini-3.5-flash"
SPEECH = "gemini-2.5-flash-preview-tts"


def call(model, method, payload):
    response = httpx.post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:{method}",
        headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]},
        json=payload, timeout=90,
    )
    if response.status_code == 429:
        raise HTTPException(429, "Gemini rate limit reached. Wait before retrying.")
    if not response.is_success:
        raise HTTPException(502, f"Gemini {model} returned HTTP {response.status_code}.")
    return response.json()


def generate(model, parts, **options):
    result = call(model, "generateContent", {"contents": [{"parts": parts}], **options})
    candidates = result.get("candidates") or []
    if not candidates or not candidates[0].get("content", {}).get("parts"):
        raise HTTPException(502, "Gemini returned no usable content.")
    return candidates[0]["content"]["parts"]


def text(parts):
    value = "".join(p.get("text", "") for p in parts if not p.get("thought")).strip()
    if not value:
        raise HTTPException(502, "Gemini returned no text.")
    return value


def provider(path, **kwargs):
    body = kwargs.get("json", {})
    if path == "embeddings":
        inputs = body["input"]
        if isinstance(inputs, str):
            inputs = [inputs]
        requests = [{"model": f"models/{EMBEDDING}", "outputDimensionality": 1536,
                     "content": {"parts": [{"text": item}]}} for item in inputs]
        result = call(EMBEDDING, "batchEmbedContents", {"requests": requests})
        vectors = result.get("embeddings", [])
        if len(vectors) != len(inputs) or any(len(v.get("values", [])) != 1536 for v in vectors):
            raise HTTPException(502, "Gemini returned an incomplete embedding batch.")
        return httpx.Response(200, json={"data": [{"embedding": v["values"], "index": i}
                                                  for i, v in enumerate(vectors)]})
    if path == "chat/completions":
        system, user = body["messages"]
        parts = generate(FLASH, [{"text": user["content"]}],
                         systemInstruction={"parts": [{"text": system["content"]}]})
        return httpx.Response(200, json={"choices": [{"message": {"content": text(parts)}}]})
    if path == "audio/transcriptions":
        _, audio, mime = kwargs["files"]["file"]
        mime = (mime or "").split(";")[0]
        if mime in {"audio/webm", "video/webm", "audio/mp4", "video/mp4"}:
            decoded = subprocess.run(
                ["ffmpeg", "-v", "error", "-protocol_whitelist", "pipe", "-i", "pipe:0",
                 "-t", "600", "-ac", "1", "-ar", "16000", "-f", "s16le", "pipe:1"],
                input=audio, capture_output=True, timeout=45)
            if decoded.returncode:
                raise HTTPException(422, "Could not decode this recording.")
            buffer = io.BytesIO()
            with wave.open(buffer, "wb") as wav:
                wav.setparams((1, 2, 16000, 0, "NONE", ""))
                wav.writeframes(decoded.stdout)
            audio, mime = buffer.getvalue(), "audio/wav"
        parts = generate(FLASH, [{"text": "Transcribe the recording verbatim. Return only the transcript."},
                                 {"inlineData": {"mimeType": mime, "data": base64.b64encode(audio).decode()}}])
        return httpx.Response(200, json={"text": text(parts)})
    if path == "audio/speech":
        parts = generate(SPEECH, [{"text": body["input"]}], generationConfig={
            "responseModalities": ["AUDIO"], "speechConfig": {
                "voiceConfig": {"prebuiltVoiceConfig": {"voiceName": "Kore"}}}})
        data = next((p["inlineData"] for p in parts if "inlineData" in p), None)
        if not data:
            raise HTTPException(502, "Gemini returned no speech.")
        encoded = subprocess.run(["lame", "--silent", "-r", "--little-endian", "-s", "24",
                                  "--bitwidth", "16", "-m", "m", "-", "-"],
                                 input=base64.b64decode(data["data"]), capture_output=True, check=True, timeout=60)
        return httpx.Response(200, content=encoded.stdout)
    raise ValueError("Unsupported Gemini operation")
