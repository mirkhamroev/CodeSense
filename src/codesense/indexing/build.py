import hashlib
import json
from itertools import batched

import httpx
from botocore.exceptions import ClientError
from fastapi import HTTPException

from codesense.indexing.chunks import chunks
from codesense.indexing.snapshots import file_groups, github_snapshot, uploaded_snapshot
from codesense.integrations.embeddings import embeddings
from codesense.integrations.objects import get, put
from codesense.integrations.providers import configured, embedding_model


def vectors_for(batch, namespace):
    texts=[item["text"] or " " for item in batch]
    digest=hashlib.sha256(json.dumps(texts,ensure_ascii=False).encode()).hexdigest()
    key=f"{namespace}/embeddings/{embedding_model()}/batches/{digest}"
    try:
        return json.loads(get(key))
    except ClientError as exc:
        if exc.response["Error"]["Code"]!="NoSuchKey":
            raise
    vectors=embeddings(texts)
    put(key,json.dumps(vectors).encode())
    return vectors


def build_index(identifier,user,payload):
    prefix=f"{user.namespace}/indexes/{identifier}"
    result={}
    if payload.get("archive"):
        result=uploaded_snapshot(payload["snapshot"],prefix)
    elif "snapshot" not in payload:
        result=github_snapshot(payload["remote"],prefix,user.actor)
    groups=file_groups({"payload":payload,"result":result})
    semantic=bool(payload.get("embedding_model") == embedding_model() and configured())
    parts=[]
    count=0
    url=f"http://qdrant:6333/collections/index_{identifier.hex}"
    with httpx.Client(timeout=30) as client:
        if semantic:
            response=client.get(url)
            if response.status_code==404:
                response=client.put(url,json={"vectors":{"size":1024 if embedding_model() == "zehn-embed" else 1536,"distance":"Cosine"}})
            response.raise_for_status()
        for files in groups:
            for batch in batched(chunks(files),128):
                key=f"{prefix}/chunks-{len(parts)}"
                put(key,json.dumps(batch,ensure_ascii=False).encode())
                parts.append(key)
                if semantic:
                    for offset in range(0,len(batch),16):
                        subset=batch[offset:offset+16]
                        try:
                            vectors=vectors_for(subset,user.namespace)
                        except (HTTPException,httpx.RequestError) as exc:
                            semantic=False
                            result["embedding_warning"]=exc.detail if isinstance(exc,HTTPException) else "Embedding service unreachable."
                            break
                        points=[{"id":count+offset+i,"vector":v,"payload":entry} for i,(entry,v) in enumerate(zip(subset,vectors,strict=True))]
                        client.put(url+"/points?wait=true",json={"points":points}).raise_for_status()
                count+=len(batch)
    return {**result,"index_parts":parts,"chunks":count,"semantic_ready":semantic}
