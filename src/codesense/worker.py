import ast
import hashlib
import json
import logging
import os
import sys
import time
from uuid import UUID, uuid5

import httpx
from sqlalchemy import text

from codesense.runtime import answer, broker, engine, get, job, provider, put


def chunks(files):
    for path, source in files.items():
        lines = source.splitlines()
        starts = {1}
        if path.endswith(".py"):
            try:
                starts.update(n.lineno for n in ast.walk(ast.parse(source)) if isinstance(n,(ast.ClassDef,ast.FunctionDef,ast.AsyncFunctionDef)))
            except SyntaxError:
                pass
        boundaries = sorted(starts | {len(lines)+1})
        for first,last in zip(boundaries,boundaries[1:]):
            for line in range(first,last,80):
                yield {"path":path,"line":line,"text":"\n".join(lines[line-1:min(line+79,last-1)])[:8000]}


def embedding(value):
    return provider("embeddings",json={"model":"text-embedding-3-small","input":value}).json()["data"][0]["embedding"]


def process(kind, identifier, user, payload):
    if kind=="index":
        entries=list(chunks(json.loads(get(payload["snapshot"]))))
        key=f"{user}/indexes/{identifier}"
        put(key,json.dumps(entries).encode())
        if os.getenv("OPENAI_API_KEY") and entries:
            url=f"http://qdrant:6333/collections/index_{identifier.hex}"
            with httpx.Client(timeout=30) as client:
                if client.get(url).status_code==404:
                    client.put(url,json={"vectors":{"size":1536,"distance":"Cosine"}}).raise_for_status()
                for i,item in enumerate(entries):
                    point={"id":i,"vector":embedding(item["text"] or " "),"payload":item}
                    client.put(url+"/points?wait=true",json={"points":[point]}).raise_for_status()
        return {"chunks":len(entries),"key":key}
    if kind=="export":
        review=job(UUID(payload["review"]),user,"review")
        key=f"{user}/exports/{identifier}.json"
        put(key,json.dumps(review["result"]).encode())
        return {"key":key}
    repo=job(UUID(payload["repository"]),user,"index")
    files=json.loads(get(repo["payload"]["snapshot"]))
    response=httpx.post("http://sandbox-manager:8000/check",json=files,timeout=35)
    response.raise_for_status()
    evidence=response.json()
    terms=set(payload["diff"].lower().split())
    entries=json.loads(get(repo["result"]["key"]))
    entries.sort(key=lambda item:len(terms.intersection(item["text"].lower().split())),reverse=True)
    report={"syntax_findings":evidence,"diff":payload["diff"],"context":entries[:4]}
    if os.getenv("OPENAI_API_KEY"):
        if entries:
            url=f"http://qdrant:6333/collections/index_{UUID(payload['repository']).hex}/points/search"
            hits=httpx.post(url,json={"vector":embedding(payload["diff"][:8000]),"limit":4,"with_payload":True},timeout=30)
            hits.raise_for_status()
            report["semantic_context"]=[hit["payload"] for hit in hits.json()["result"]]
        report["suggestions"]=answer("Review this diff against the supplied standards. Mark unverified suggestions explicitly.",dict(report,standards=payload["standards"]))
    return report


def run_one(kind):
    # The transaction holds the row lock. Disconnect rolls back the claim.
    with engine.connect() as conn:
        row=conn.execute(text("""SELECT * FROM service_jobs WHERE kind=:kind AND status='queued'
            AND available_at<=now() ORDER BY created_at LIMIT 1 FOR UPDATE SKIP LOCKED"""),{"kind":kind}).mappings().first()
        if not row:
            return False
        try:
            result=process(kind,row["id"],row["owner_id"],row["payload"])
            status="done"
        except Exception as exc:
            logging.warning("Job %s failed (%s)",row["id"],type(exc).__name__)
            status="failed" if row["attempts"]>=2 else "queued"
            result={"error":type(exc).__name__}
        conn.execute(text("""UPDATE service_jobs SET status=:status,result=CAST(:result AS jsonb),
            attempts=attempts+1,available_at=now()+interval '5 seconds' WHERE id=:id"""),
            dict(status=status,result=json.dumps(result),id=row["id"]))
        conn.commit()
        return True


if __name__=="__main__":
    kind=sys.argv[1]
    while True:
        try:
            if not run_one(kind):
                broker().blpop(kind,timeout=2)
        except Exception:
            logging.exception("Worker unavailable")
            time.sleep(3)
