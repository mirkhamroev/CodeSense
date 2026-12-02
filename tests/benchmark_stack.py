"""Seeded local review benchmark. Run against a blank-key Compose deployment."""

import io
import json
import os
import secrets
import statistics
import time
from uuid import uuid4
from zipfile import ZipFile

import httpx

from smoke_stack import wait

CASES = [
    (
        "wrong sum",
        "def combine(a, b):\n    return a - b\n",
        "self.assertEqual(combine(3, 2), 5)",
        True,
    ),
    (
        "empty input",
        "def combine(a, b):\n    return a[0] + b\n",
        "self.assertEqual(combine([], 0), 0)",
        True,
    ),
    (
        "clean sum",
        "def combine(a, b):\n    return a + b\n",
        "self.assertEqual(combine(3, 2), 5)",
        False,
    ),
    (
        "clean empty",
        "def combine(a, b):\n    return sum(a) + b\n",
        "self.assertEqual(combine([], 0), 0)",
        False,
    ),
]


def main():
    results = []
    with httpx.Client(
        base_url=os.getenv("CODESENSE_URL", "http://localhost:8080/api/"), timeout=30
    ) as client:
        account = {
            "email": f"{uuid4()}@example.test",
            "password": secrets.token_urlsafe(20),
        }
        client.post("register", json=account).raise_for_status()
        client.headers["Authorization"] = (
            "Bearer "
            + client.post("login", json=account).raise_for_status().json()["token"]
        )
        standards = "\n".join(
            ["Use consistent timestamps."] * 32
            + ["Do not use print in combine arithmetic functions."]
        )
        version = (
            client.post("standards", files={"file": ("style.md", standards.encode())})
            .raise_for_status()
            .json()["version"]
        )
        cases = [
            *CASES,
            (
                "standard violation",
                "def combine(a,b):\n    print(a)\n    return a+b\n",
                "self.assertEqual(combine(1,2),3)",
                True,
            ),
            (
                "valid indexing",
                "def combine(a,b):\n    return a[0]+b if a else b\n",
                "self.assertEqual(combine([],1),1)",
                False,
            ),
        ]
        for name, source, check, defect in cases:
            data = io.BytesIO()
            with ZipFile(data, "w") as archive:
                archive.writestr("logic.py", source)
                for i in range(5):
                    archive.writestr(
                        f"decoy{i}.py", "def unrelated():\n    return None\n"
                    )
                archive.writestr(
                    "test_logic.py",
                    "import unittest\nfrom logic import combine\nclass Checks(unittest.TestCase):\n    def test_result(self):\n        "
                    + check
                    + "\n",
                )
            indexed = wait(
                client,
                client.post(
                    "repositories/archive",
                    files={"file": ("head.zip", data.getvalue())},
                ),
            )
            lines = source.splitlines()
            diff = (
                "--- /dev/null\n+++ b/logic.py\n@@ -0,0 +1,"
                + str(len(lines))
                + " @@\n"
                + "\n".join("+" + line for line in lines)
            )
            start = time.monotonic()
            reviewed = wait(
                client,
                client.post(
                    "reviews",
                    json={
                        "repository": indexed["id"],
                        "diff": diff,
                        "standard_version": version,
                    },
                ),
            )
            evidence = reviewed["result"]
            results.append(
                dict(
                    case=name,
                    defect=defect,
                    flagged=evidence["tests"]["status"] == "failed"
                    or bool(evidence["findings"]),
                    candidate=any(t in source for t in ("a - b", "a[0]", "print(")),
                    base_code=any(
                        c["path"] == "logic.py" for c in evidence["baseline_context"]
                    ),
                    base_standard=any(
                        c["line"] == 33 for c in evidence["standard_baseline"]
                    ),
                    ranked_standard=any(
                        c["line"] == 33 for c in evidence["standard_context"]
                    ),
                    seconds=round(time.monotonic() - start, 3),
                    retrieved=any(c["path"] == "logic.py" for c in evidence["context"]),
                )
            )
    tp = sum(r["flagged"] and r["defect"] for r in results)
    fp = sum(r["flagged"] and not r["defect"] for r in results)
    print(
        json.dumps(
            {
                "cases": results,
                "precision": tp / max(tp + fp, 1),
                "recall": tp / sum(r["defect"] for r in results),
                "false_positive_rate": fp / sum(not r["defect"] for r in results),
                "baseline_code_recall_at_4": statistics.mean(
                    r["base_code"] for r in results
                ),
                "baseline_standard_recall_at_4": statistics.mean(
                    r["base_standard"] for r in results
                ),
                "ranked_standard_recall_at_4": statistics.mean(
                    r["ranked_standard"] for r in results
                ),
                "candidate_precision": sum(
                    r["candidate"] and r["defect"] for r in results
                )
                / sum(r["candidate"] for r in results),
                "candidate_recall": sum(r["candidate"] and r["defect"] for r in results)
                / sum(r["defect"] for r in results),
                "candidate_false_positive_rate": sum(
                    r["candidate"] and not r["defect"] for r in results
                )
                / sum(not r["defect"] for r in results),
                "retrieval_recall_at_4": sum(r["retrieved"] for r in results)
                / len(results),
                "median_review_seconds": statistics.median(
                    r["seconds"] for r in results
                ),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
