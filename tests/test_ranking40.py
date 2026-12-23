import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts/p35"))


class TestRanking40(unittest.TestCase):
    def test_technical_nouns(self):
        from katala_web_research.intent_client import unnamed

        for query in ("ネットワーク機器の導入", "録音デバイスの選定", "割り込み要求の抑制"):
            self.assertTrue(unnamed(query))
        self.assertFalse(unnamed("子供用の文房具の選定"))

    def test_linux_role(self):
        from role_pair import role

        a = "https://docs.kernel.org/driver-api/usb/writing_usb_driver.html"
        b = "https://docs.kernel.org/usb/overview.html"
        self.assertGreater(role("機器用のドライバを実装する", a), role("機器用のドライバを実装する", b))
        self.assertGreater(role("通信規格の全体像を調べたい", b), role("通信規格の全体像を調べたい", a))

    def test_order(self):
        from role_pair import rerank

        rows = [
            dict(url="https://docs.kernel.org/" + p, title="", intents=[], summary="")
            for p in ("index.html", "driver-api/a.html", "driver-api/b.html")
        ]
        hits = [dict(url=r["url"], score=3 - i, logit=None) for i, r in enumerate(rows)]
        rerank("ドライバを作成する", hits, rows, None)
        self.assertEqual(hits[0]["url"], rows[0]["url"])
        rerank("ドライバを作成する", hits, rows, [1, 0, 0, 0, 0, 0])
        self.assertEqual(hits[0]["url"], rows[1]["url"])
        self.assertEqual([h["score"] for h in hits], [3, 2, 1])
        self.assertEqual(hits[2]["url"], rows[2]["url"])

    def test_distinct_symbols(self):
        from operation_keys import key

        from katala_web_research.intent_client import unnamed

        host = "doc.rust-lang.org"
        self.assertTrue(unnamed("モジュール分割のための宣言"))
        self.assertEqual(key("デバッグ時だけ式のパターンを検査したい", host), "macro.debug_assert_matches")
        self.assertEqual(key("式のパターンを検査したい", host), "macro.assert_matches")
        self.assertEqual(key("型引数の制約をまとめて記述したい", host), "keyword.where")
        self.assertFalse(key("型引数の制約ではなく関数を定義する", host))

    def test_role_alone_cannot_override_stronger_matching_evidence(self):
        from role_pair import rerank

        q = "利用者空間に要求を転送する"
        rows = [
            dict(url="https://docs.kernel.org/" + p, title="", summary="", intents=[t])
            for p, t in [("guide.html", q), ("uapi/other.html", "無関係")]
        ]
        hits = [dict(url=r["url"], score=2 - i) for i, r in enumerate(rows)]
        rerank(q, hits, rows, [1.3, 0, 0.2, 0, 0, 0])
        self.assertEqual(hits[0]["url"], rows[0]["url"])
