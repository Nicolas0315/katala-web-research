import importlib.util
import os
import sys
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from katala_web_research import intent_client as client
from katala_web_research import rustxng
from katala_web_research.archive import Archive
from katala_web_research.models import PageSnapshot, SearchResult

HERE = Path(__file__).resolve().parents[1] / "scripts" / "p35"
RUST = "https://doc.rust-lang.org/std/"
DOCKER = "https://docs.docker.com/reference/cli/docker/"
QUERY = "Rustで値を順番に取り出したい"


class ClientTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "archive.db"
        self.link = RUST + "iter/struct.Once.html"
        with closing(Archive(self.path)) as db:
            for link in [self.link, DOCKER + "container/ls/", DOCKER + "container/rm/"]:
                db.upsert_page(PageSnapshot(link, "archive title", "official body", "test", "2026"))

    def test_purpose_scope(self):
        self.assertTrue(client.eligible("rust", QUERY))
        self.assertTrue(client.eligible("javascript", "JavaScriptでタブを閉じたい"))
        self.assertFalse(client.eligible("rust", "Rustでstd::iter::onceを使いたい"))
        self.assertFalse(client.eligible("rust", "Rust iterate over a list"))
        self.assertFalse(client.eligible("rust", "RustとDockerを比較したい"))
        self.assertFalse(client.eligible("git", "Gitで履歴を見たい"))

    @patch.dict(os.environ, {"KWR_FUSED": "intent35", "KWR_INTENT_SOCKET": "local"}, clear=True)
    @patch.object(client, "exchange")
    @patch.object(rustxng, "fetch")
    def test_local_inputs_and_authoritative_text(self, fetch, exchange):
        fetch.return_value = [SearchResult(title="different", url=self.link)]
        exchange.return_value = {"hits": [{"url": self.link, "title": "invented", "score": 2, "logit": 0.1}]}
        result = rustxng.search(QUERY, 1, self.path)
        fetch.assert_called_once_with(1, QUERY)
        exchange.assert_called_once_with("local", "rust", QUERY)
        self.assertFalse(result["external_attempted"])
        self.assertFalse(result["warnings"])
        hit = result["results"][0]
        self.assertEqual(hit["title"], "archive title")
        self.assertEqual(hit["snippet"], "official body")
        self.assertEqual(hit["metadata"]["gpu_logit"], 0.1)
        self.assertEqual(hit["metadata"]["engine_ranks"]["rustxng"], 1)

    @patch.dict(os.environ, {"KWR_FUSED": "intent35", "KWR_INTENT_SOCKET": "local"}, clear=True)
    @patch.object(client, "exchange", side_effect=OSError)
    @patch.object(rustxng, "fetch")
    def test_model_fallback_and_explicit_operations(self, fetch, exchange):
        fetch.return_value = [SearchResult(title="Rust", url=self.link, source="rustxng")]
        result = rustxng.search(QUERY, 1, self.path)
        self.assertTrue(result["results"])
        self.assertIn("Intent ranking unavailable", result["warnings"])
        exchange.reset_mock()
        rustxng.search("Dockerで未使用のネットワークを削除したい", 1, self.path)
        rustxng.search("Rustでread_to_stringの用途を調べたい", 1, self.path)
        rustxng.search(QUERY, 1, self.path, 2)
        exchange.assert_not_called()

    def test_reject_mismatched_untrusted_results(self):
        item = {"url": self.link, "score": 1}
        for rows in [
            [dict(item, url="https://doc.rust-lang.org.evil.org/")],
            [dict(item, url=RUST + "unknown")],
            [dict(item, score="NaN")],
            [dict(item, logit=float("inf"))],
            [item, item],
        ]:
            with self.assertRaises(ValueError):
                client.resolve(self.path, "rust", QUERY, {"hits": rows})

    def test_read_only_filter_survives_reranking(self):
        hits = [{"url": DOCKER + "container/" + kind + "/", "score": 0.5} for kind in ("rm", "ls")]
        selected = client.resolve(self.path, "docker", "Dockerでコンテナを削除せずに一覧表示したい", {"hits": hits})
        self.assertEqual([h.url for h in selected], [DOCKER + "container/ls/"])

    def test_explicit_gui_does_not_force_terminal_or_restore_blocked_commands(self):
        gui = "https://docs.docker.com/desktop/example/"
        with closing(Archive(self.path)) as db:
            db.upsert_page(PageSnapshot(gui, "Desktop", "screen", "test", "2026"))
        urls = [gui, DOCKER + "container/rm/", DOCKER + "container/ls/"]
        data = {"hits": [{"url": u, "score": 3 - i} for i, u in enumerate(urls)]}
        for place, expected in [("管理画面から", gui), ("端末から", urls[-1])]:
            q = f"Dockerで{place}コンテナを一覧表示したい"
            result = client.resolve(self.path, "docker", q, data)
            self.assertEqual(result[0].url, expected)
            self.assertNotIn(urls[1], {h.url for h in result})


class EvidenceTests(unittest.TestCase):
    def test_creator_links_require_source(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            import evidence

            rows = [
                (
                    RUST + "iter/struct.Step.html",
                    "Step",
                    "Expand descriptionAn iterator created by the step() function.",
                ),
                (RUST + "iter/fn.step.html", "step", "Expand descriptionWalk fixed steps. §Examples step(2)§Panics"),
                (RUST + "str/struct.Split.html", "Split", "Expand descriptionCreated with the method split."),
                (
                    RUST + "primitive.str.html",
                    "str",
                    "Sourcepub fn split(&self) -> Split Returns substrings. §Examples text.split()§Panics",
                ),
                (RUST + "iter/index.html", "module", "Expand descriptionCreated by the step() function."),
            ]
            a, _, b, _, other = evidence.build(rows)
            self.assertEqual(a["parent"], rows[1][0])
            self.assertIn("step(2)", a["example"])
            self.assertEqual(b["creator"], "str::split")
            self.assertIn("substrings", b["method"])
            self.assertNotIn("parent", other)
            self.assertNotIn("parent", next(evidence.build(rows[:1])))

    @unittest.skipUnless(importlib.util.find_spec("numpy"), "optional numpy")
    def test_alignment_and_independent_channels(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            import numpy as np
            from indexing import join
            from ranking import Candidates, channel
            from signals import Overlap, grams

            source = [{"url": RUST + str(i)} for i in range(2)]
            generated = [dict(r, stamp="x", intents=[r["url"]]) for r in reversed(source)]
            self.assertEqual(next(join(source, generated))["intents"], [source[0]["url"]])
            for rows in (generated[:1], [generated[1]] * 2, [dict(generated[0], stamp="m"), generated[1]]):
                with self.assertRaises(ValueError):
                    list(join(source, rows))
            self.assertFalse(channel(np.zeros(8)).any())
            self.assertTrue(np.array_equal(channel(np.array([1, 1]))[:, 2], np.ones(2)))
            scores = Overlap(["反復子の要素を返す", "メモリを確保する", "表示する"]).scores(grams("イテレータ"))
            self.assertEqual(int(np.argmax(scores)), 0)
            x = np.zeros((200, 25))
            x[175, 7] = 1
            items = Candidates(np.arange(200), x).select(-np.arange(200), 64)
            self.assertIn(175, items.ids)
            self.assertEqual(64, len(set(items.ids)))

    def test_overloads_match_the_returned_iterator(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            import evidence

            doc = "Source§fn into_iter(self) -> Iter<'a,T> ⓘborrowed 1.2.0 · Source§fn into_iter(self) -> IntoIter<T> ⓘowned"
            self.assertIn("owned", evidence.section(doc, "into_iter", "IntoIter"))
            self.assertEqual(evidence.section(doc, "into_iter", "Unknown"), "")
            row = (
                RUST + "collections/struct.Example.html",
                "Example",
                "Expand descriptionOther iterators are created by Example::iter.",
            )
            self.assertNotIn("creator", next(evidence.build([row])))

    def test_generation_resource_limits(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            from generate import validate_limits

            validate_limits(48, 76, 384)
            validate_limits(16, 96, 160, "focused")
            for batch, limit in [(17, 160), (16, 161)]:
                with self.assertRaises(ValueError):
                    validate_limits(batch, 96, limit, "focused")
            for bad in ((0, 76, 384), (144, 76, 384), (48, 512, 384), (48, 76, 0), (48, 76, 385)):
                with self.assertRaises(ValueError):
                    validate_limits(*bad)

    def test_intent_validation_excludes_instruction_echo(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            from generate import valid

            q = "動画を途中で停止したい"
            self.assertEqual(valid(f"1. {q}。\n2. {q}。\n以下の回答を参照してください"), [q])
            self.assertEqual(valid("file only\nhttps://example.org/から取得する\n短い"), [])

    @unittest.skipUnless(importlib.util.find_spec("numpy"), "optional numpy")
    def test_generation_artifacts_are_scoped_and_deduplicated(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            from indexing import grounded

            value = "集合の共通部分を求める"
            self.assertEqual(
                grounded(
                    {"url": RUST + "collections/"},
                    [value + tail for tail in (" want", ".want", "wanted", " want to find", "")],
                ),
                [value],
            )
            phrase = "コンポジットファイルを読みたい"
            self.assertEqual(grounded({"url": DOCKER + "compose/"}, [phrase]), ["Composeファイルを読みたい"])
            self.assertEqual(grounded({"url": DOCKER + "image/"}, [phrase]), [phrase])
            self.assertEqual(
                grounded({"url": DOCKER + "ai-governance/"}, ["AI治理の方針を管理したい"]),
                ["AIガバナンスの方針を管理したい"],
            )
            self.assertEqual(grounded({"url": RUST + "collections/"}, ["wantを検索したい"]), ["wantを検索したい"])

    @unittest.skipUnless(importlib.util.find_spec("numpy"), "optional numpy")
    def test_scoped_terminology_and_qualifiers(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            from constraints import score
            from indexing import grounded

            np_doc = {"url": "https://numpy.org/doc/stable/reference/generated/numpy.arcsinh.html"}
            self.assertEqual(grounded(np_doc, ["双曲線逆正接を計算したい"]), ["逆双曲線正弦を計算したい"])
            self.assertEqual(
                grounded({"url": DOCKER + "image/ls", "title": "List images"}, ["画像を一覧表示したい"]),
                ["イメージを一覧表示したい"],
            )
            self.assertEqual(
                grounded({"url": DOCKER + "container/ls", "title": "List containers"}, ["画像を探したい"]),
                ["画像を探したい"],
            )

            def make(name):
                return {"url": RUST + "slice/struct." + name + ".html", "summary": "An iterator"}

            q = "Rustで可変スライスを後ろから区切りたい"
            self.assertGreater(score(q, make("RSplitMut")), score(q, make("SplitMut")))
            self.assertGreater(score(q, make("RSplitMut")), score(q, make("RSplit")))

    @unittest.skipUnless(importlib.util.find_spec("numpy"), "optional numpy")
    def test_mismatched_index_and_pure_host_scope(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            import numpy as np
            from ranking import Index, Request

            rows = [dict(url=url + "index.html", title="", summary="", intents=[]) for url in (RUST, DOCKER)]
            with self.assertRaises(ValueError):
                Index(rows, [np.ones((1, 3))])
            with self.assertRaises(ValueError):
                Index(rows, [np.full((2, 3), np.nan)])
            index = Index(rows, [np.array([[0.0, 1.0], [1.0, 0.0]])] * 3)
            group = index.retrieve(Request(QUERY, "doc.rust-lang.org"), np.array([1.0, 0.0]))
            self.assertEqual([0], group.ids.tolist())

    def test_ownership_and_open_bounds(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            from constraints import preferences

            host = "doc.rust-lang.org"

            def prefer(query, keys):
                return preferences(query, host, [dict(url=RUST + path + ".html", summary="") for path in keys])

            paths = ["collections/hash_map/struct.IntoKeys", "collections/hash_map/struct.Keys"]
            a, b = prefer("Rustでハッシュ表を消費してキーを取り出す", paths)
            self.assertGreater(a, b)
            a, b = prefer("Rustでハッシュ表の所有権を移さずキーを取り出す", paths)
            self.assertLess(a, b)
            a, b = prefer("Rustで終点を含めずに範囲を作る", ["ops/struct.RangeInclusive", "ops/struct.Range"])
            self.assertLess(a, b)

    def test_receiver_and_scope_are_soft_preferences(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            from constraints import preferences

            host = "docs.kernel.org"
            rows = [{"url": "https://" + host + "/" + section + "/example.html"} for section in ("power", "trace")]
            neutral = preferences("Linuxで使い方を調べたい", host, rows)
            self.assertEqual(neutral, [0.0, 0.0])
            a, b = preferences("Linuxで休止中の電力消費を抑えたい", host, rows)
            self.assertGreater(a, b)
            self.assertEqual(b, neutral[1])


@unittest.skipUnless(
    all(importlib.util.find_spec(m) for m in ("numpy", "lightgbm", "scipy")), "optional ML training stack"
)
class ModelTests(unittest.TestCase):
    def test_residual_fits_only_present_positive_negative_pairs(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            import numpy as np
            from learning import fit_projection

            features = np.asarray([[[1, 0], [-2, 0]], [[4, 1], [5, 0]], [[0, 9], [0, 2]], [[3, 4], [0, 8]]])
            targets = np.array([[1, 0], [0, 1], [0, 0], [1, 1]])

            def learn(start, end):
                labels = targets[start:end]
                zeros = np.zeros_like(labels)
                return fit_projection(features[start:end], zeros, zeros, zeros, labels)

            w = learn(0, 4)
            self.assertGreater(w[0], 0.0)
            np.testing.assert_allclose(w, learn(0, 2))
            with self.assertRaises(ValueError):
                learn(2, 4)

    def test_select_by_scope_before_cross_encoding(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            import numpy as np
            from pipeline import WIDTH, prioritize
            from ranking import Candidates, Request

            items = [{"url": "https://docs.kernel.org/trace/" + str(i)} for i in range(WIDTH + 1)]
            items[2]["url"] = "https://docs.kernel.org/power/example.html"
            group = Candidates(np.arange(WIDTH + 1), np.zeros((WIDTH + 1, 5)))
            req = Request("Linuxで電力消費を抑えたい", "docs.kernel.org")
            ordered, idx, hints = prioritize([req], [group], items)
            self.assertEqual(idx[0, 0], 2)
            self.assertGreater(hints[0, 2], hints[0, 1])
            self.assertEqual(ordered[0].ids.tolist(), [2, 0, 1, *range(3, WIDTH + 1)])
            np.testing.assert_array_equal(group.ids, np.arange(WIDTH + 1))

    def test_screen_keeps_features_and_evidence_with_the_candidate(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            import numpy as np
            from pipeline import screen_shortlist
            from ranking import Candidates

            ids = np.array([9, 4, 6, 8, 7])
            x = np.zeros((5, 7))
            x[:, 0] = ids * 2
            source = Candidates(ids, x)
            hints = np.array([[0.05, 0.02, 0.0, -0.1, 0.0]])
            scores = np.array([[1.0, 2.0, 4.0]])
            groups, bias, extra = screen_shortlist([source], hints, scores)
            self.assertEqual(groups[0].ids.tolist(), [6, 4, 9, 8, 7])
            np.testing.assert_array_equal(groups[0].x[:, 0], groups[0].ids * 2)
            np.testing.assert_allclose(bias, [[0.0, 0.02, 0.05, -0.1, 0.0]])
            np.testing.assert_allclose(extra, [[4.0, 2.0, 1.0]])
            self.assertEqual(ids.tolist(), [9, 4, 6, 8, 7])
            groups, bias, extra = screen_shortlist([source], hints, scores, [{9: 1.0, 8: 4.0}])
            self.assertEqual(groups[0].ids.tolist(), [9, 6, 4, 8, 7])
            np.testing.assert_allclose(bias, [[0.05, 0.0, 0.02, -0.1, 0.0]])
            np.testing.assert_allclose(extra, [[1.0, 4.0, 2.0]])
            for invalid in ([[1]], [[0] * 6], [[0, float("nan")]]):
                with self.assertRaises(ValueError):
                    screen_shortlist([source], hints, np.array(invalid))


@unittest.skipUnless(importlib.util.find_spec("mlx"), "optional Apple Silicon inference")
class CompactTests(unittest.TestCase):
    def test_batch_layout_preserves_query_document_boundaries(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            import numpy as np
            from compact_cross import CompactReranker

            m = CompactReranker.__new__(CompactReranker)
            m.tokens = lambda q: [9, 10] if q == "query" else [12] * 100
            z = m.batch(["query", "long"], [[[6, 7]], [[99] * 100]], 96, capacity=4)
            self.assertEqual(z.shape, (4, 96))
            self.assertEqual(z[0, :10].tolist(), [0, 9, 10, 2, 2, 6, 7, 2, 1, 1])
            self.assertEqual(z[1, 49:52].tolist(), [2, 2, 99])
            self.assertEqual(z[1, -1], 2)
            self.assertTrue(np.all(z[2:, 2:] == 1))
            for docs, limit, capacity in (([], 96, 0), ([[]], 96, 0), ([[[1], [2]]], 96, 1), ([[[1]]], 20, 0)):
                with self.assertRaises(ValueError):
                    m.batch(["query"], docs, limit, capacity)

    def test_screen_report_uses_original_context_and_goals(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            from compact_cross import description

            r = dict(
                url=DOCKER + "images/", path="images", title="Source", summary="Original", intents=["用途を調べたい"]
            )
            self.assertIn("用途を調べたい Source Original", description(r))
            self.assertIn("新しい説明", description(dict(r, extra=dict(title="別の資料", summary="新しい説明"))))


@unittest.skipUnless(importlib.util.find_spec("numpy"), "optional numpy")
class EnrichmentTests(unittest.TestCase):
    def test_localized_descriptions_are_aligned_and_bounded(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            from purpose_vectors import localized

            src = [dict(url=DOCKER + str(i), intents=["fallback"]) for i in range(2)]
            rows = [dict(url=RUST + "other"), *src]
            goals = [dict(url=r["url"], stamp="v", intents=[]) for r in reversed(src)]
            goals[0]["intents"] = ["one", "one", "two", "three"]
            self.assertEqual(localized(rows, [(src, goals)]), {1: ["fallback"], 2: ["one", "two"]})
            self.assertEqual(localized(rows, []), {})
            for shards in [
                [(src, goals), (src, goals)],
                [(src, goals[:1])],
                [(src, [goals[0]] * 2)],
                [(src, [goals[0], dict(goals[1], stamp="w")])],
                [(src[:1], goals[1:])],
                [(rows, goals)],
            ]:
                with self.assertRaises(ValueError):
                    localized(rows, shards)
            with self.assertRaises(ValueError):
                localized(rows + [rows[0]], [(src, goals)])

    def test_purpose_vectors_match_their_origin_and_missing_is_neutral(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]), tempfile.TemporaryDirectory() as tmp:
            import numpy as np
            from indexing import checksum
            from purpose_vectors import Purposes
            from ranking import Index

            root = Path(tmp)
            (root / "index.json").write_text("{}")
            rows = [dict(url=url, title="", summary="", intents=[]) for url in (DOCKER + "a", DOCKER + "b", RUST)]
            index = Index(rows, [np.ones((3, 2))] * 3)
            v = np.eye(2, dtype=np.float32)
            origin = checksum(root / "index.json")

            def save(ids, matrix, stamp=origin):
                np.savez(root / "purposes.npz", indices=np.array(ids, dtype=np.int32), vectors=matrix, origin=stamp)
                return Purposes(root, index)

            purposes = save([0, 1], v)
            self.assertEqual(purposes.compare([0, 1], v[0]), {0: 8.0, 1: -8.0})
            self.assertEqual(purposes.compare([1], v[0]), {1: 0.0})
            self.assertEqual(purposes.compare([2], v[0]), {})
            self.assertEqual(purposes.preliminary({}), {})
            self.assertEqual(purposes.preliminary({0: 2.0}), {0: 2.0})
            rust = save([2], v[:1])
            bonus = {2: 2.0}
            self.assertEqual(rust.preliminary(bonus), {2: 1.0})
            self.assertEqual(bonus, {2: 2.0})
            for ids in ([0, 0], [1, 0], [-1, 1], [0, 3], [1]):
                with self.assertRaises(ValueError):
                    save(ids, v)
            for invalid in (v * 2, v * 0, v * np.nan, v[:, :1], v.astype(float)):
                with self.assertRaises(ValueError):
                    save([0, 1], invalid)
            with self.assertRaises(ValueError):
                save([0, 1], v, "stale")

    def test_extra_descriptions_require_complete_separate_shards(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            from indexing import enrich, view

            source = [
                dict(
                    url=DOCKER + str(i),
                    title="source",
                    path="reference/cli/example",
                    summary="official",
                    intents=["first"],
                )
                for i in range(2)
            ]
            detail = [dict(x, title="command", summary="operation") for x in source]
            goals = [dict(url=x["url"], stamp="key", intents=["extra " + x["url"][-1]]) for x in reversed(source)]
            enriched = list(enrich(source, [(detail, goals)]))
            self.assertEqual(enriched[0]["intents"], ["extra 0", "first"])
            self.assertEqual(view(enriched[0], "goals"), "first")
            self.assertIn("operation", view(enriched[0], "source"))
            self.assertEqual(source[0]["intents"], ["first"])
            for bad in [
                [(detail, goals[:-1])],
                [(detail[:1], goals[1:])],
                [(detail, [goals[0]] * 2)],
                [(detail, goals), (detail, goals)],
                [(detail, [goals[0], dict(goals[1], stamp="other")])],
            ]:
                with self.assertRaises(ValueError):
                    list(enrich(source, bad))

    def test_mdn_availability_banner_has_a_bounded_match(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            from indexing import paired, web_description

            prefix = "Baseline 広く利用可能 完全な互換性情報を見る もっと詳しく "
            self.assertEqual(web_description(prefix + "機能の本文"), "機能の本文")
            self.assertEqual(web_description(prefix), prefix)
            article = "本文" * 130 + prefix + "末尾"
            self.assertEqual(web_description(article), article)
            data = dict(
                url="https://developer.mozilla.org/ja/docs/Web/API/Foo",
                title="Foo",
                path="ja/docs/Web/API/Foo",
                summary=prefix + "本文",
            )
            self.assertNotIn("Baseline", paired(data))
            self.assertTrue(data["summary"].startswith("Baseline"))

    def test_operation_roles_become_evidence_without_changing_scope(self):
        with patch.object(sys, "path", [str(HERE), *sys.path]):
            from roles import roles

            api = "https://developer.mozilla.org/ja/docs/Web/API/"
            pages = [{"url": api + name} for name in ("Event/Event", "Node/example_event")]
            self.assertGreater(*roles("イベントを自分で作りたい", "developer.mozilla.org", pages))
            self.assertEqual(roles("イベントを自分で作りたい", "docs.docker.com", pages), [0.0, 0.0])


@unittest.skipUnless(importlib.util.find_spec("numpy"), "requires numpy")
class ProjectionPipeTests(unittest.TestCase):
    def test_drain_reply_before_next_row(self):
        from types import SimpleNamespace

        with patch.object(sys, "path", [str(HERE), *sys.path]):
            import projection

        pipe = SimpleNamespace(stdin=SimpleNamespace(fileno=lambda: 1), stdout=SimpleNamespace(fileno=lambda: 2))
        pending = bytearray()

        def ready(readers, writers, errors, timeout):
            if pending:
                self.assertIn(pipe.stdout, readers)
                return readers, [], []
            return [], writers, []

        def write(fd, data):
            pending.extend(data[:2])
            return len(pending)

        def read(fd, size):
            result = bytes(pending)
            pending.clear()
            return result

        with (
            patch.object(projection.select, "select", ready),
            patch.object(projection.os, "write", write),
            patch.object(projection.os, "read", read),
        ):
            self.assertEqual(projection.Projection._exchange(pipe, b"abcd", size=4), b"abcd")
