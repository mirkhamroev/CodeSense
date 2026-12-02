"""Read unified diff hunks and validate proposed patches against a pinned snapshot."""

import re

HEADER = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


def parse(diff):
    files = []
    lines = diff.splitlines()
    i = 0
    while i < len(lines):
        if not lines[i].startswith("--- "):
            i += 1
            continue
        old = lines[i][4:].split("\t")[0].removeprefix("a/")
        i += 1
        if i >= len(lines) or not lines[i].startswith("+++ "):
            raise ValueError("Missing destination path")
        new = lines[i][4:].split("\t")[0].removeprefix("b/")
        for path in (old, new):
            if path != "/dev/null" and (
                not path
                or path.startswith("/")
                or {"..", ".git"} & set(path.split("/"))
            ):
                raise ValueError("Invalid diff path")
        entry = {"old": old, "new": new, "hunks": []}
        i += 1
        while i < len(lines) and (match := HEADER.match(lines[i])):
            a, n, b, m = match.groups()
            left, right = int(n or 1), int(m or 1)
            hunk = {"old_line": int(a), "new_line": int(b), "lines": []}
            i += 1
            while left or right:
                if i >= len(lines) or not lines[i] or lines[i][0] not in " +-":
                    raise ValueError("Truncated diff hunk")
                line = lines[i]
                left -= int(line[0] != "+")
                right -= int(line[0] != "-")
                if min(left, right) < 0:
                    raise ValueError("Invalid hunk counts")
                hunk["lines"].append(line)
                i += 1
                if i < len(lines) and lines[i].startswith("\\ No newline"):
                    i += 1
            entry["hunks"].append(hunk)
        if not entry["hunks"]:
            raise ValueError("Expected a unified diff hunk")
        files.append(entry)
    if not files:
        raise ValueError("Expected a unified diff")
    return files


def validate_head(changes, snapshot):
    for item in changes:
        path = item["new"]
        if path == "/dev/null":
            if item["old"] in snapshot:
                raise ValueError("Deleted path still present in snapshot")
            continue
        if path not in snapshot:
            raise ValueError(f"Changed file missing from head snapshot ({path})")
        lines = snapshot[path].splitlines()
        for hunk in item["hunks"]:
            start = max(0, hunk["new_line"] - 1)
            expected = [line[1:] for line in hunk["lines"] if not line.startswith("-")]
            if lines[start : start + len(expected)] != expected:
                raise ValueError("Diff does not match indexed head snapshot")


def apply_patch(diff, snapshot):
    updated = dict(snapshot)
    for item in parse(diff):
        old, new = item["old"], item["new"]
        if old != "/dev/null" and old not in updated:
            raise ValueError("Patch source unavailable")
        if old != new and new in updated:
            raise ValueError("Patch destination already exists")
        original = updated.get(old, "")
        lines = original.splitlines()
        offset = 0
        for hunk in item["hunks"]:
            before = [s[1:] for s in hunk["lines"] if not s.startswith("+")]
            after = [s[1:] for s in hunk["lines"] if not s.startswith("-")]
            start = hunk["old_line"] - (1 if before else 0) + offset
            if (
                start < 0
                or start > len(lines)
                or lines[start : start + len(before)] != before
            ):
                raise ValueError("Patch conflicts with pinned head")
            lines[start : start + len(before)] = after
            offset += len(after) - len(before)
        if old != "/dev/null" and old != new:
            del updated[old]
        if new != "/dev/null":
            updated[new] = "\n".join(lines) + ("\n" if lines else "")
    return updated
