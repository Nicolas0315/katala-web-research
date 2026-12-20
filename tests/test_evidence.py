import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from katala_web_research import evidence, operations
from katala_web_research.archive import Archive
from katala_web_research.models import SearchResult


class EvidenceTests(unittest.TestCase):
    def test_compounds_and_scope(self):
        with tempfile.TemporaryDirectory() as d, closing(Archive(Path(d) / "db")) as db:
            for host in ["docs.python.org", "ja.react.dev"]:
                db.conn.execute(
                    "INSERT INTO pages(url,title,content,source,fetched_at) VALUES(?,?,?,0,0)",
                    (f"https://{host}/a", "例", "優先順位の変更、実行順序の指定"),
                )
            db.conn.commit()
            evidence.build(db.path, Path(d))
            found = evidence.find(db, "Pythonで実行順序を指定したい", Path(d))
            self.assertEqual([h.url for h in found], ["https://docs.python.org/a"])

    def test_read_intent(self):
        for query, target in [
            ("Dockerで未使用のボリュームを一覧にして", "volume/ls"),
            ("Dockerでコンテナ内のプロセス一覧", "container/top"),
            ("Dockerでネットワークに接続中のコンテナを確認", "network/inspect"),
        ]:
            hits = [
                SearchResult(title=p, url="https://docs.docker.com/reference/cli/docker/" + p + "/", score=s)
                for p, s in [("volume/prune", 30), ("container/ls", 12), (target, 8)]
            ]
            operations.apply(query, hits)
            self.assertTrue(hits[0].url.endswith(target + "/"))
            self.assertFalse(any("prune" in h.url for h in hits))

    def test_delete_is_not_a_lookup(self):
        self.assertFalse(operations.read_only("Dockerで一覧から選んでボリュームを削除したい"))
        self.assertTrue(operations.read_only("Dockerで削除せずに未使用イメージを確認"))

    def test_product_prototypes(self):
        try:
            import numpy as np
        except ImportError:
            self.skipTest("requires semantic dependencies")
        from katala_web_research.prototypes import Prototypes

        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "prototypes.npz"
            prefix = "https://git-scm.com/docs/"
            urls = [prefix + name for name in ("a", "b", "c")] + ["https://other.example/"]
            centers = np.eye(4, 384)
            centers[3] = centers[0]
            np.savez(path, urls=urls, centers=centers)
            index = Prototypes(path)
            self.assertEqual(list(index.best(centers[0], prefix)), [urls[0]])
            self.assertFalse(index.best(centers[0], "https://other.example/"))
            np.savez(path, urls=urls, centers=centers[:2])
            with self.assertRaises(ValueError):
                Prototypes(path)

    def test_explicit_manual_survives_lookup(self):
        for command in ("stop", "rmi", "disconnect", "leave"):
            with self.subTest(command=command):
                url = f"https://docs.docker.com/reference/cli/docker/{command}/"
                hits = [SearchResult(title=command, url=url, score=5)]
                operations.apply(f"docker {command} のオプションを確認", hits)
                self.assertEqual([h.url for h in hits], [url])

    def test_stopped_container_lookup(self):
        self.assertEqual(operations.docker_target("Dockerで停止したコンテナを一覧表示"), "container/ls")
        self.assertEqual(operations.docker_target("Dockerで停止しているコンテナを一覧表示"), "container/ls")
        self.assertFalse(operations.read_only("Dockerで一覧から選んだコンテナを停止したい"))

    def test_operation_explanations_keep_the_manual(self):
        for action in ("コンテナを停止する", "ネットワークからコンテナを切断する", "スウォームから離脱する"):
            with self.subTest(action=action):
                self.assertFalse(operations.read_only(f"Dockerで{action}方法を確認したい"))
        self.assertTrue(operations.read_only("Dockerで切断せずにネットワークを確認"))

    def test_listing_properties_does_not_promote_container_list(self):
        for noun, target in [("環境変数", "container/inspect"), ("ファイル", ""), ("名前", "container/ls")]:
            with self.subTest(noun=noun):
                self.assertEqual(operations.docker_target(f"Dockerでコンテナの{noun}一覧を確認したい"), target)
