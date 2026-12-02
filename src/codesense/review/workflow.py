"""Persist each completed graph node and reserve physical patch runs across retries."""

import json
import re
from typing import TypedDict
from uuid import UUID

import httpx
from langgraph.graph import END, START, StateGraph
from sqlalchemy import text

from codesense.db import engine
from codesense.integrations.embeddings import embedding
from codesense.indexing.snapshots import indexed_entries
from codesense.integrations.providers import answer, configured, embedding_model
from codesense.review.diffs import apply_patch, parse
from codesense.review.retrieval import rank, standard_sections


class State(TypedDict):
    report: dict


def review_graph(identifier, payload, repository, files):
    thread = str(identifier)

    def checkpoint(name):
        with engine.connect() as conn:
            return conn.scalar(
                text(
                    "SELECT checkpoint FROM job_checkpoints WHERE job_id=:thread AND checkpoint_id=:name"
                ),
                dict(thread=thread, name=name),
            )

    def save(name, data):
        with engine.begin() as conn:
            return conn.execute(
                text("""INSERT INTO job_checkpoints(job_id,checkpoint_id,checkpoint)
                VALUES(:thread,:name,CAST(:data AS jsonb)) ON CONFLICT DO NOTHING RETURNING checkpoint_id"""),
                dict(thread=thread, name=name, data=json.dumps(data)),
            ).scalar()

    def check(snapshot):
        response = httpx.post(
            "http://sandbox-manager:8000/check", json=snapshot, timeout=130
        )
        response.raise_for_status()
        return response.json()

    def retrieve(report):
        entries = indexed_entries(repository["result"])
        semantic = []
        if (
            repository["result"].get("chunks",1)
            and repository["result"].get("semantic_ready",True)
            and configured()
            and repository.get("payload", {}).get("embedding_model", "text-embedding-3-small") == embedding_model()
        ):
            url = f"http://qdrant:6333/collections/index_{UUID(payload['repository']).hex}/points/search"
            hits = httpx.post(
                url,
                json={
                    "vector": embedding(payload["diff"][:8000]),
                    "limit": 32 if embedding_model() == "zehn-embed" else 4,
                    "with_payload": True,
                },
                timeout=30,
            )
            if hits.status_code != 404:
                hits.raise_for_status()
                semantic = [hit["payload"] for hit in hits.json()["result"]]

        baseline, selected = rank(payload["diff"], entries, semantic)
        report.update(
            diff=payload["diff"],
            context=selected,
            baseline_context=baseline,
            standard_context=payload.get("standard_context", []),
            standard_baseline=payload.get("standard_baseline", []),
        )
        if "coverage" in payload:
            report["coverage"] = payload["coverage"]
        if payload.get("standards"):
            _, guidance = rank(
                payload["diff"], list(standard_sections(payload["standards"], None))
            )
            report["standard_context"] += guidance

    def verify(report):
        if files is None:
            evidence={"syntax_findings":[],"tests":{"status":"skipped","log":"Full snapshot exceeds sandbox input capacity. No verification was run."}}
        else:
            evidence = check(files)
        findings = [
            dict(item, severity="high", rule="syntax")
            for item in evidence["syntax_findings"]
        ]
        findings.extend(evidence.get("lint_findings", []))
        if evidence["tests"]["status"] == "failed":
            for path, line in re.findall(
                r'File "([^"]+)", line (\d+)', evidence["tests"]["log"]
            ):
                if path in files:
                    findings.append(
                        dict(
                            path=path,
                            line=int(line),
                            rule="test",
                            severity="high",
                            message="Frame in failing sandbox test. See the test log for the assertion and traceback.",
                        )
                    )
        for section in report["standard_context"]:
            for offset, line in enumerate(section["text"].splitlines()):
                if re.search(
                    r"(?i)\b(?:avoid|forbid|never use|do not use)\s+`?print(?:\(\))?`?\b",
                    line,
                ):
                    for call in evidence.get("print_calls", []):
                        findings.append(
                            dict(
                                **call,
                                severity="medium",
                                rule="standard",
                                message="Direct print call conflicts with the selected standard.",
                                citation={
                                    "version": section["path"],
                                    "line": section["line"] + offset,
                                    "text": line,
                                },
                            )
                        )
        report.update(evidence)
        report["findings"] = list(
            {(f["path"], f["line"], f["rule"]): f for f in findings}.values()
        )
        report["revision"] = (repository.get("payload", {}).get("remote") or {}).get(
            "sha"
        ) or repository.get("payload", {}).get("snapshot", "").split("/")[-1]

    def analyze(report):
        if configured():
            if len(payload["diff"]) > 200000:
                notes = []
                diff = payload["diff"]
                for offset in range(0, len(diff), 60000):
                    section = f"analyze_section_{offset}"
                    note = checkpoint(section)
                    if note is None:
                        note = {"text": answer(
                            "Review this section of the pull request against the supplied standards. Cite available paths and lines.",
                            {"diff": diff[offset:offset+60000], "standards": payload["standards"]},
                        )}
                        save(section, note)
                    notes.append(note["text"])
                report["suggestions"] = "\n".join(notes)
                return
            report["suggestions"] = answer(
                "Review the diff against the supplied standards. Cite relevant lines and label unverified suggestions.",
                dict(report, standards=payload["standards"]),
            )

    def repair(report):
        if not configured() or len(payload["diff"]) > 200000 or not (
            report["syntax_findings"] or report["tests"]["status"] == "failed"
        ):
            return
        affected = {item["new"] for item in parse(payload["diff"])}
        context = {
            "findings": report,
            "files": {p: files[p][:8000] for p in affected if p in files},
        }
        for attempt in range(4):
            if not save(f"patch-slot-{attempt}", {"reserved": True}):
                continue
            proposal = answer(
                "Suggest a minimal corrective unified diff against the supplied head. Keep test coverage intact. Return only the patch, or an empty response.",
                context,
            ).strip()
            if not proposal:
                break
            if proposal.startswith("```"):
                proposal = "\n".join(proposal.splitlines()[1:-1])
            try:
                revised = apply_patch(proposal, files)
            except ValueError as exc:
                context["error"] = str(exc)
                continue
            protected = {
                p
                for p in files.keys() | revised.keys()
                if "tests" in p.split("/")
                or p.split("/")[-1].startswith("test")
                or p.endswith("_test.py")
            }
            if revised == files or any(
                files.get(p) != revised.get(p) for p in protected
            ):
                context["error"] = "The corrective patch must preserve the test suite."
                continue
            outcome = check(revised)
            acceptable = (
                {"passed"}
                if report["tests"]["status"] == "failed"
                else {"passed", "skipped"}
            )
            if (
                not outcome["syntax_findings"]
                and outcome["tests"]["status"] in acceptable
            ):
                report.update(verified_patch=proposal, patch_checks=outcome)
                break
            context["previous_check"] = outcome

    def node(name, operation):
        def execute(state):
            report = checkpoint(name)
            if report is None:
                report = dict(state["report"])
                operation(report)
                save(name, report)
            return {"report": report}

        return execute

    graph = StateGraph(State)
    previous = START
    for operation in (retrieve, verify, analyze, repair):
        name = operation.__name__
        graph.add_node(name, node(name, operation))
        graph.add_edge(previous, name)
        previous = name
    graph.add_edge(previous, END)
    return graph.compile().invoke({"report": {}})["report"]
