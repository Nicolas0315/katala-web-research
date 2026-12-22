import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from katala_web_research import api_intent, rescue
from katala_web_research import operation_match as op
from katala_web_research.archive import Archive
from katala_web_research.models import PageSnapshot, SearchResult


class RescueTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        db = Archive(self.root / "archive")
        self.addCleanup(db.close)
        self.db = db
        for name in ("sum", "ma.sum", "ndarray.sum"):
            db.upsert_page(
                PageSnapshot(
                    op.NUMPY + name + ".html", name, "sum(x, axis=None, keepdims=False) Returns int", "official", "now"
                )
            )
        for name in ("ratechange_event", "playbackRate", "timeupdate_event", "currentTime"):
            db.upsert_page(PageSnapshot(api_intent.ROOT + "HTMLMediaElement/" + name, name, "body", "official", "now"))

        db.close()
        self.db = Archive(self.root / "archive", read_only=True)
        self.addCleanup(self.db.close)

    def test_numpy_form(self):
        for q, leaf in (
            ("マスク付きの行ごとの合計", "ma.sum"),
            ("合計を計算するメソッド", "ndarray.sum"),
            ("軸に沿って合計", "sum"),
        ):
            self.assertEqual(op.numpy_pages(self.db, q)[0].url, op.NUMPY + leaf + ".html")

    def test_state_or_event(self):
        for q, leaf in (
            ("動画の再生速度を調べる", "playbackRate"),
            ("動画の再生速度が変化したら通知", "ratechange_event"),
            ("通知なしで動画の再生位置を取得", "currentTime"),
        ):
            hits = op.mdn(self.db, q)
            self.assertTrue(hits[0].url.endswith("/" + leaf))
            self.assertTrue(all(h.url.endswith("_event") == leaf.endswith("_event") for h in hits))

    def test_event_hosts_and_properties(self):
        self.db.close()
        cases = [
            ("キーを押したときに通知", "Element/keydown_event"),
            ("ダブルクリックのイベント", "Element/dblclick_event"),
            ("印刷前に通知", "Window/beforeprint_event"),
            ("イベントの発生元を取得", "Event/target"),
            ("マウスイベントの横座標を取得", "MouseEvent/clientX"),
        ]
        db = Archive(self.root / "archive")
        self.addCleanup(db.close)
        for _, name in cases:
            db.upsert_page(PageSnapshot(api_intent.ROOT + name, name, "body", "official", "now"))
        for q, name in cases:
            with self.subTest(q=q):
                self.assertIn(api_intent.ROOT + name, [h.url for h in op.mdn(db, q)])

    def test_rescue(self):
        hits = [
            SearchResult(
                url=str(i), title="", score=i, metadata={"engine_ranks": {"ruri": i + 1}, "selection_score": 100 - i}
            )
            for i in range(80)
        ]
        (self.root / "rescue.json").write_text(json.dumps([2, [1] + [0] * 32]))
        chosen = rescue.select(hits, hits[:64], self.root)
        self.assertEqual(chosen[:62], hits[:62])
        self.assertEqual(chosen[62:], hits[79:77:-1])

    def test_rescue_preserves_direct_target(self):
        hits = [
            SearchResult(
                url=str(i), title="", score=i, metadata={"engine_ranks": {"ruri": i + 1}, "selection_score": -i}
            )
            for i in range(80)
        ]
        hits[63].metadata["engine_ranks"]["target"] = 1
        (self.root / "rescue.json").write_text(json.dumps([2, [1] + [0] * 32]))
        chosen = rescue.select(hits, hits[:64], self.root)
        self.assertIn(hits[63], chosen)
        self.assertEqual(len(chosen), 64)
        self.assertIn(hits[-1], chosen)

    def test_invalid(self):
        file = self.root / "rescue.json"
        file.write_text("[17,[]]")
        with self.assertRaises(ValueError):
            rescue.load(file, (1, 2, 3))
