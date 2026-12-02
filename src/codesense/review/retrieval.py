import heapq
import re
import os

from codesense.integrations import zehn


def terms(text):
    return set(re.findall(r"[a-z_][a-z_0-9]+", text.lower()))


def rank(query, entries, semantic=(), limit=4):
    """Fuse lexical and vector rankings, then boost exact file and symbol matches."""
    words = terms(query)

    def overlap(item):
        return len(words & terms(item["text"]))

    def shareable(entry):
        name = entry["path"].rsplit("/", 1)[-1]
        return name != ".env" and not name.startswith(".env.")

    entries = filter(shareable, entries)
    semantic = [entry for entry in semantic if shareable(entry)]
    lexical = heapq.nlargest(max(40,limit),entries,key=overlap)
    scores = {}
    candidates = {}
    for ranking in (lexical, semantic):
        for position, item in enumerate(ranking[:40]):
            key = (item["path"], item["line"])
            candidates[key] = item
            scores[key] = scores.get(key, 0) + 1 / (20 + position)

    def score(key):
        item = candidates[key]
        symbol = item.get("symbol", "").split(".")[-1].lower()
        imports = " ".join(item.get("imports", []))
        return (
            scores[key]
            + 0.08 * (item["path"] in query)
            + 0.06 * (symbol in words)
            + 0.003 * len(words & terms(imports))
        )

    ordered = [candidates[k] for k in sorted(candidates, key=score, reverse=True)]
    if os.getenv("ZEHN_API_KEY") and ordered:
        pool = ordered[:40]
        result = zehn.provider("rerank", json={
            "query": query[:4000], "documents": [entry["text"][:4000] for entry in pool],
            "top_n": min(limit, len(pool)),
        }).json()
        indices = [row["index"] for row in result["results"]]
        if any(type(i) is not int or not 0 <= i < len(pool) for i in indices):
            raise ValueError("ZEHNMIND returned an invalid rerank index")
        ordered = [pool[i] for i in indices]
    return lexical[:limit], ordered[:limit]


def standard_sections(document, version):
    lines = document.splitlines()
    for i in range(0, len(lines), 8):
        yield {
            "path": version or "Review guidance",
            "line": i + 1,
            "end_line": min(len(lines), i + 8),
            "text": "\n".join(lines[i : i + 8])[:8000],
        }
