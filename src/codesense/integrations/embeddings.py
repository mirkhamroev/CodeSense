from codesense.integrations.providers import provider


def embedding(value):
    return provider(
        "embeddings", json={"model": "text-embedding-3-small", "input": value}
    ).json()["data"][0]["embedding"]


def embeddings(texts):
    response=provider("embeddings",json={"model":"text-embedding-3-small","input":texts})
    rows=sorted(response.json()["data"],key=lambda row:row.get("index",0))
    if len(rows)!=len(texts):
        from fastapi import HTTPException
        raise HTTPException(502,"Embedding service returned an incomplete batch.")
    return [row["embedding"] for row in rows]
