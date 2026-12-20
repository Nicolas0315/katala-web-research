from __future__ import annotations

import hashlib
import io
import json
import os
import sqlite3
import subprocess
import tempfile
import unittest
from contextlib import closing, redirect_stderr, redirect_stdout
from pathlib import Path

from katala_web_research.cli import main


class EvidenceCommand(unittest.TestCase):
    def test_immutable_versions_and_rechecks(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            repo = root / "checkout"
            repo.mkdir()
            archive = root / "archive.sqlite"
            owner = "example-personal/research"
            path = "sample.json"
            env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
            env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)

            def git(*args):
                return subprocess.check_output(["git", "-C", str(repo), *args], env=env).decode().strip()

            git("init", "-q")
            git("remote", "add", "origin", f"git@github.com:{owner}.git")

            def revision(content):
                (repo / path).write_bytes(content)
                git("add", "--", path)
                git("-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-qm", "fixture")
                commit = git("rev-parse", "HEAD")
                return {"repository": owner, "commit_sha": commit, "exit_code": 0, "result": "PASS",
                        "actual_result": {"artifact": {"repository": owner, "source_path": path, "commit_sha": commit,
                                                       "git_blob": git("rev-parse", commit + ":" + path), "bytes": len(content),
                                                       "sha256": hashlib.sha256(content).hexdigest()}},
                        "unindexed_note": "DO NOT COPY NOTE"}

            def invoke(args):
                out, err = io.StringIO(), io.StringIO()
                with redirect_stdout(out), redirect_stderr(err):
                    rc = main(args)
                return rc, out.getvalue(), err.getvalue()

            def request(action, record, admission=owner + ":" + path, fingerprint=None):
                raw = json.dumps(record).encode()
                receipt = root / "receipt.json"
                receipt.write_bytes(raw)
                return invoke(["repos", "evidence", action, "--checkout", str(repo), "--admit-personal", admission,
                               "--receipt", str(receipt), "--receipt-sha256", fingerprint or hashlib.sha256(raw).hexdigest(),
                               "--archive", str(archive), "--json"])

            old = revision(b'{"private_body":"first result"}')
            new = revision(b'{"private_body":"second result"}')
            (repo / path).write_bytes(b"dirty workspace; the operator admitted a commit")
            self.assertNotEqual(request("check", old)[0], 0)
            self.assertFalse(archive.exists())
            a, b = (json.loads(request("add", record)[1]) for record in (old, new))
            self.assertTrue(a["inserted"] and b["inserted"])
            self.assertNotEqual(a["document_url"], b["document_url"])
            self.assertFalse(json.loads(request("add", old)[1])["inserted"])
            self.assertTrue(json.loads(request("check", old)[1])["verified"])
            self.assertEqual(request("check", new)[0], 0)
            # Another authenticated receipt for the same artifact/revision has its own identity.
            other = json.loads(request("add", {**old, "receipt_note": "second observation"})[1])
            self.assertNotEqual(a["document_url"], other["document_url"])
            for term, expected in [(a["artifact_sha256"], {a["document_url"], other["document_url"]}),
                                   (b["commit_sha"], {b["document_url"]}), (b["receipt_sha256"], {b["document_url"]})]:
                result = invoke(["repos", "query", term, "--archive", str(archive), "--json"])
                self.assertEqual({hit["document_url"] for hit in json.loads(result[1])}, expected)
            self.assertNotEqual(request("add", old, fingerprint="0"*64)[0], 0)
            self.assertNotEqual(request("add", old, admission=owner + ":*.json")[0], 0)
            self.assertNotEqual(request("add", {**old, "exit_code": 1})[0], 0)
            wrong = {**new, "actual_result": {"artifact": {**new["actual_result"]["artifact"], "sha256": "0"*64}}}
            self.assertNotEqual(request("add", wrong)[0], 0)
            wrong_path = {**new, "actual_result": {"artifact": {**new["actual_result"]["artifact"], "source_path": ".env"}}}
            self.assertNotEqual(request("add", wrong_path, admission=owner + ":.env")[0], 0)
            git("remote", "set-url", "origin", "https://github.com/other/repository.git")
            self.assertNotEqual(request("check", old)[0], 0)
            git("remote", "set-url", "origin", f"https://github.com/{owner}")
            with closing(sqlite3.connect(archive)) as database, database:
                rows = database.execute("SELECT content, repo_path, indexed_at FROM repo_documents").fetchall()
                self.assertEqual(len(rows), 3)
                self.assertNotIn("private_body", repr(rows))
                self.assertNotIn("DO NOT COPY NOTE", repr(rows))
                self.assertNotIn(td, repr(rows))
                database.execute("UPDATE repo_documents SET content='changed' WHERE repo_name=?",
                                 (owner + "@" + old["commit_sha"],))
            self.assertNotEqual(request("check", old)[0], 0)
            self.assertNotEqual(request("add", old)[0], 0)
            self.assertEqual(request("check", new)[0], 0)


if __name__ == "__main__":
    unittest.main()
