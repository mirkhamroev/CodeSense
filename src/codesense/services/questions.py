"""Ground follow-up questions in the authorized review and its pinned code index."""

from uuid import UUID

from codesense.indexing.snapshots import indexed_entries
from codesense.integrations.providers import answer
from codesense.review.retrieval import rank
from codesense.services.jobs import job


def discuss(question, review, user):
    source = job(UUID(review["payload"]["repository"]), user, "index")
    _, context = rank(question, indexed_entries(source["result"]))
    result = review["result"]
    tests = result.get("tests") or {}
    evidence = {
        "revision": result.get("revision"),
        "tests": {"status": tests.get("status"), "log": str(tests.get("log", ""))[-6000:]},
        "findings": [
            {field: str(finding.get(field, ""))[:500] for field in ("path", "line", "rule", "message")}
            for finding in (result.get("findings") or [])[:16]
        ],
        "suggestions_excerpt": (result.get("suggestions") or "")[:3000],
        "diff_excerpt": (result.get("diff") or "")[:4000],
        "related_code": [
            {"path": item["path"], "line": item["line"], "text": item["text"][:1200]}
            for item in context
        ],
    }
    return answer(question, evidence)
