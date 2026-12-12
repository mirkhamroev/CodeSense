"""Render an authorized review result as a plain-text report."""

from io import StringIO


def format_report(record):
    result = record["result"] or {}
    findings = result.get("findings", result.get("syntax_findings", []))
    tests = result.get("tests") or {}
    with StringIO() as report:
        print(
            "Review report",
            f"Review ID: {record['id']}",
            f"Revision: {result.get('revision') or 'Unavailable'}",
            f"Sandbox tests: {tests.get('status') or 'Unavailable'}",
            f"Findings: {len(findings)}",
            sep="\n",
            file=report,
        )

        def section(title, body):
            print(f"\n{title}\n{'=' * len(title)}\n{body}", file=report)

        if coverage := result.get("coverage"):
            omitted = coverage.get("omitted", [])
            section("Coverage", "\n".join([
                f"{coverage['reviewed']} text patches reviewed across {coverage['total']} changed files.",
                f"{coverage['empty']} empty files. {len(omitted)} unavailable patches.",
                *omitted,
            ]))
        if not findings:
            section("Findings", "No findings reported.")
        else:
            print("\nFindings\n========", file=report)
            for finding in findings:
                location = f"{finding['path']}:{finding['line']}"
                print(f"\n{location}  {finding.get('severity', '')}  {finding.get('rule', '')}",
                      finding["message"], sep="\n", file=report)
                if citation := finding.get("citation"):
                    print(f"Standard, line {citation['line']}: {citation.get('text', '')}", file=report)
        section("Sandbox log", tests.get("log") or "No test output.")
        if suggestions := result.get("suggestions"):
            section("Unverified model suggestions", suggestions)
        if patch := result.get("verified_patch"):
            section("Verified patch", patch)
        for title, key in (
            ("Related code", "context"),
            ("Baseline code matches", "baseline_context"),
            ("Relevant standards", "standard_context"),
            ("Baseline standards matches", "standard_baseline"),
        ):
            if snippets := result.get(key):
                section(title, "\n\n".join(
                    f"{item['path']}:{item['line']}\n{item['text']}" for item in snippets
                ))
        if diff := result.get("diff"):
            section("Unified diff", diff)
        return report.getvalue()
