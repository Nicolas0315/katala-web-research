"""Verify one explicitly admitted Git artifact against an independently pinned JSON receipt."""
from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
from pathlib import Path
from urllib.parse import quote

from .models import RepoDocument, utc_now_iso


def evidence_document(checkout: Path, admission: str, receipt: Path, receipt_sha256: str) -> RepoDocument:
    repository, sep, path = admission.partition(":")
    if (not sep or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.-]*/[A-Za-z0-9_][A-Za-z0-9_.-]*", repository)
            or not re.fullmatch(r"[A-Za-z0-9_./ -]+", path)
            or any(not part or part.startswith(".") for part in path.split("/"))):
        raise ValueError("admit one literal OWNER/REPO:relative/path")
    if not re.fullmatch(r"[a-f0-9]{64}", receipt_sha256):
        raise ValueError("expected the independently known receipt SHA-256")
    if receipt.suffix.lower() != ".json" or receipt.is_symlink() or not receipt.is_file():
        raise ValueError("expected one regular JSON receipt")
    with receipt.open("rb") as stream:
        raw = stream.read(1024 * 1024 + 1)
    if len(raw) > 1024 * 1024 or hashlib.sha256(raw).hexdigest() != receipt_sha256:
        raise ValueError("receipt size or SHA-256 mismatch")
    record = json.loads(raw)
    if (not isinstance(record, dict) or type(record.get("exit_code")) is not int or record["exit_code"] != 0
            or record.get("result") not in ("PASS", "VERIFIED", "SUCCEEDED")):
        raise ValueError("expected a successful artifact receipt")
    actual = record.get("actual_result")
    artifact = actual.get("artifact") if isinstance(actual, dict) else None
    if not isinstance(artifact, dict) or artifact.get("repository") != repository or artifact.get("source_path") != path:
        raise ValueError("receipt does not name the admitted artifact")
    commit, oid, expected = (artifact.get(k) for k in ("commit_sha", "git_blob", "sha256"))
    size = artifact.get("bytes")
    if (not isinstance(commit, str) or not re.fullmatch(r"[a-f0-9]{40}", commit)
            or not isinstance(oid, str) or not re.fullmatch(r"[a-f0-9]{40}", oid)
            or not isinstance(expected, str) or not re.fullmatch(r"[a-f0-9]{64}", expected)
            or type(size) is not int or size < 0
            or record.get("repository") != repository or record.get("commit_sha") != commit):
        raise ValueError("receipt needs consistent repository, commit, Git blob, byte count and SHA-256")

    # Only Git plumbing executes. Disable partial-clone fetching, replacement objects, checkout
    # filters and external credentials; the working copy and its programs are never opened.
    env = {k: os.environ[k] for k in ("PATH", "SystemRoot", "WINDIR") if k in os.environ}
    env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_NO_REPLACE_OBJECTS="1",
               GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="", GIT_TERMINAL_PROMPT="0", GIT_OPTIONAL_LOCKS="0")
    command = ["git", "-C", str(checkout), "--literal-pathspecs"]
    def git(*args: str) -> bytes:
        proc = subprocess.run([*command, *args], env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL)
        if proc.returncode:
            raise ValueError("required local Git object or metadata unavailable")
        return proc.stdout

    origin = git("config", "--local", "--get", "remote.origin.url").decode().strip().removesuffix(".git")
    if origin.lower() not in {prefix + repository.lower()
                              for prefix in ("https://github.com/", "git@github.com:", "ssh://git@github.com/")}:
        raise ValueError("checkout origin differs from admitted GitHub repository")
    if git("cat-file", "-t", commit).strip() != b"commit":
        raise ValueError("expected a pinned Git commit")
    tree = git("ls-tree", "-z", commit, "--", path)
    if tree not in {f"{mode} blob {oid}\t{path}\0".encode() for mode in ("100644", "100755")}:
        raise ValueError("commit does not contain the expected regular blob at that path")
    if int(git("cat-file", "-s", oid)) != size:
        raise ValueError("Git blob size differs from receipt")
    with subprocess.Popen([*command, "cat-file", "blob", oid], env=env, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as proc:
        output = proc.stdout
        assert output is not None
        digest = hashlib.sha256()
        for chunk in iter(lambda: output.read(1024 * 1024), b""):
            digest.update(chunk)
        if proc.wait() or digest.hexdigest() != expected:
            raise ValueError("artifact SHA-256 differs from receipt")

    # Keep the verified association; artifact bodies, arbitrary receipt fields and local paths
    # stay out of FTS. Distinct receipts may refer to the same revision.
    source = f"https://github.com/{repository}/blob/{commit}/{quote(path, safe='/')}"
    metadata = {"repository": repository, "commit_sha": commit, "source_path": path, "git_blob": oid,
                "artifact_sha256": expected, "bytes": size, "receipt_sha256": receipt_sha256, "source_url": source}
    content = json.dumps(metadata, sort_keys=True, separators=(",", ":"))
    label = f"{repository}@{commit}"
    return RepoDocument(repo_path=f"https://github.com/{repository}/tree/{commit}", repo_name=label,
                        rel_path=f"{path}#receipt-sha256={receipt_sha256}", title=path.rsplit("/", 1)[-1],
                        content=content, kind="git-evidence", indexed_at=utc_now_iso(), file_size=len(content.encode()),
                        content_sha256=hashlib.sha256(content.encode()).hexdigest())
