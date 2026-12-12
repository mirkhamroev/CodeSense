"""Create a new branch for an explicitly approved patch on a linked repository."""

import os

import httpx
from fastapi import HTTPException

from codesense.review.diffs import apply_patch


from codesense.integrations.credentials import repository_token


def linked(repository, user):
    return bool(repository_token(repository, user))


def export_commit(identifier, user, source, patch):
    remote = source["payload"].get("remote") or {}
    token = repository_token(remote.get("repository"), user)
    if not token:
        raise HTTPException(403, "A linked GitHub repository is required")
    parent = remote["sha"]
    branch = f"codesense/review-{identifier}"
    marker = f"CodeSense approved patch {identifier}"
    base = f"https://api.github.com/repos/{remote['repository']}/"
    with httpx.Client(
        base_url=base,
        timeout=30,
        headers={"Authorization": "Bearer " + token},
    ) as client:
        ref = client.get(f"git/ref/heads/{branch}")
        if ref.status_code == 200:
            sha = ref.json()["object"]["sha"]
            commit = client.get(f"git/commits/{sha}").raise_for_status().json()
            if commit["message"] == marker and [
                p["sha"] for p in commit["parents"]
            ] == [parent]:
                return {"branch": branch, "sha": sha}
            raise ValueError("Export branch already exists")
        if ref.status_code != 404:
            ref.raise_for_status()
        head = client.get(f"commits/{remote['ref']}").raise_for_status().json()
        if head["sha"] != parent:
            return {
                "status": "stale",
                "reviewed_sha": parent,
                "current_sha": head["sha"],
            }
        base_tree = head["commit"]["tree"]["sha"]
        tree = (
            client.get(f"git/trees/{base_tree}", params={"recursive": "1"})
            .raise_for_status()
            .json()
        )
        if tree.get("truncated"):
            raise ValueError("Cannot validate modes of truncated tree")
        modes = {v["path"]: v["mode"] for v in tree["tree"]}
        from codesense.indexing.snapshots import source_files
        original = source_files(source)
        changed = apply_patch(patch, original)
        edits = []
        for path in sorted(original.keys() | changed.keys()):
            if original.get(path) == changed.get(path):
                continue
            mode = modes.get(path, "100644")
            if mode not in {"100644", "100755"} or (
                path in modes and path not in original
            ):
                raise ValueError(
                    "Patch conflicts with a path outside the indexed snapshot"
                )
            entry = {"path": path, "type": "blob", "mode": mode}
            entry.update(
                {"content": changed[path]} if path in changed else {"sha": None}
            )
            edits.append(entry)
        tree_sha = (
            client.post("git/trees", json={"base_tree": base_tree, "tree": edits})
            .raise_for_status()
            .json()["sha"]
        )
        sha = (
            client.post(
                "git/commits",
                json={"message": marker, "tree": tree_sha, "parents": [parent]},
            )
            .raise_for_status()
            .json()["sha"]
        )
        client.post(
            "git/refs", json={"ref": "refs/heads/" + branch, "sha": sha}
        ).raise_for_status()
        return {"branch": branch, "sha": sha}
