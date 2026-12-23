"""Corpus-derived lexical fallback across product boundaries."""

import math
import re
from collections import defaultdict


def terms(text):
    text = re.sub(r"([a-z])([A-Z])", r"\1 \2", text).lower()
    for word in re.findall("[一-龥々ァ-ヶー]{2,}|[a-z]{3,}", text):
        if word.isascii():
            yield word
        else:
            for n in (2, 3, 4):
                for i in range(len(word) - n + 1):
                    yield word[i : i + n]


class Vocabulary:
    def __init__(self, rows):
        import numpy as np

        self.size = len(rows)
        docs = defaultdict(list)
        for i, r in enumerate(rows):
            meta = r.get("extra") or {}
            title = " ".join((r["url"].split("/", 3)[-1], r.get("title", ""), meta.get("title", ""), r.get("role", "")))
            strong = set(terms(title))
            weak = set(terms(" ".join((*r.get("intents", ()), r.get("summary", "")[:160]))))
            for key in strong | weak:
                docs[key].append((i, 1.6 if key in strong else 1.0))
        self.postings = {}
        for key, items in docs.items():
            if len(items) > 192:
                continue
            ids, weights = zip(*items, strict=True)
            idf = math.log1p(len(rows) / len(ids)) * min(len(key), 4) / 3
            self.postings[key] = (np.asarray(ids, np.int32), np.asarray(weights, np.float32) * idf, idf)

    def lookup(self, q):
        import numpy as np

        result = np.zeros(self.size, np.float32)
        total = 0.0
        for k in sorted(set(terms(q))):
            if k in self.postings:
                ids, w, idf = self.postings[k]
                result[ids] += w
                total += idf
        return result / max(1.0, total)

    def extend(self, routes, scores, hosts, query):
        if len(routes) >= 2 or not len(scores):
            return routes
        # A single coincidental word must not undo an abstention.
        if not routes and not re.search(
            "型|配列|借用|ハッシュ|関数|変数|メモリ|カーネル|ドライバ|機器|入出力|スレッド|ソケット|ポインタ|文字列"
            "|エージェント|コンテナ|隔離環境|ビルド|ブラウザ|要素|イベント|オブジェクト|プロパティ|ストリーム",
            query,
        ):
            return routes
        i = int(scores.argmax())
        if scores[i] < (0.9 if routes else 0.37) or any(h == hosts[i] for h, _ in routes):
            return routes
        return [*routes, (hosts[i], 1.8 if routes else 0.0)]


def role(q, url):
    if re.search("ではなく|以外|せず", q):
        return 0.0
    if "マスク" in q and "numpy.ma." in url:
        return 0.8
    if "/std/" in url and re.search("概要|種類|使い分け|仕組み|標準機能|機能群|一覧|どんな|どのような|扱う方法", q):
        return 1.3 if url.endswith("/index.html") else 0.0
    if "/api/" in url.lower() or url.endswith("_event"):
        event = url.endswith("_event")
        if re.search("監視|発生時|検知|通知を受|発生したとき", q):
            return 1.1 if event else 0.0
        if event and re.search("設定|書き換|呼び出|作成|生成|実行", q):
            return -1.0
        if "ボタン" in q and "button" in url.lower():
            return 0.6
        if "入力欄" in q and "input" in url.lower():
            return 0.6
    return 0.0
