"""Learn a top-two correction from historical results, without URL-specific weights."""

import json
import math
import re
from pathlib import Path

ROLES = (
    ("全体像|概要|概説|基本的な仕組み|入門|仕組みを理解", "overview|intro|concept|summary|/index[.]html"),
    ("ドライバ.*(?:書|実装|作成|作る|開発)|ドライバから|ドライバに", "driver-api|writing|/drivers/|consumer"),
    ("実装手順|手順|構築|導入|設定方法|使い始め", "howto|usage|guide|setup|install|tutorial|quick"),
    ("利用者空間|ユーザー空間", "userspace|user.mode|/uapi|/usr|userland"),
    ("設計|内部構造|アーキテクチャ", "design|architecture|internal"),
    ("違い|よくある|使い分け", "faq|comparison"),
    ("設定項目|調整項目|制御項目", "controls|parameter|config"),
    ("通知を受け|通知機能", "notif|event"),
    ("規約|通信方式|通信手順|プロトコル", "protocol|standard"),
    ("監視|統計情報", "stat|monitor|trace"),
)
CUES = (
    ("関数を定義|関数を宣言", "keyword.fn"),
    ("変数.*宣言|束縛", "keyword.let"),
    ("基本ソフト|オペレーティングシステム", "constant.os"),
    ("借用|参照型", "primitive.reference"),
    ("定数", "constant."),
    ("基本型", "primitive."),
    ("マクロ", "macro."),
    ("マスク付き|欠損", ".ma."),
    ("文字列専用", "chararray"),
    ("行列自身|行列オブジェクト", ".matrix."),
    ("版を|バージョン|どの版", "/version"),
    ("一覧|列挙", "/list|/ls"),
    ("イベント.*通知|発生を検知", "_event"),
    ("音声|音響|楽器", "/sound/|audio"),
    ("タイマー|時間分解能", "timer"),
)


def role(query, url):
    if not url.startswith("https://docs.kernel.org/") or re.search("ではなく|以外の", query):
        return 0
    path = url.lower()
    return min(2, sum(bool(re.search(cue, query) and re.search(pattern, path)) for cue, pattern in ROLES))


def features(query, row):
    url = row["url"].lower()
    terms = {query[i : i + 2] for i in range(len(query) - 1)}

    def overlap(text):
        return sum(t in text for t in terms) / max(1, len(terms))

    leaf = url.rstrip("/").split("/")[-1]
    return (
        role(query, row["url"]),
        min(2, sum(bool(re.search(c, query) and any(x in url for x in p.split("|"))) for c, p in CUES)),
        max((overlap(t) for t in row["intents"]), default=0.0),
        overlap(row["title"]),
        overlap(row["summary"][:350]),
        float(leaf in {"index.html", "overview", "index", "overview.html"}),
    )


def delta(query, rows):
    a, b = [features(query, r) for r in rows]
    return [y - x for x, y in zip(a, b, strict=True)]


def load(path):
    try:
        values = json.loads(path.read_text())
        if (
            isinstance(values, list)
            and len(values) == 6
            and all(type(v) in (int, float) and math.isfinite(v) and abs(v) < 20 for v in values)
        ):
            return values
    except (OSError, ValueError, OverflowError):
        pass
    return None


def rerank(query, hits, rows, weights):
    if not weights or len(hits) < 2 or re.search("ではなく|以外の|せず|しない", query):
        return
    diff = delta(query, rows[:2])
    # A directory name alone is weak evidence against a more specific document.
    if diff[0] > 0 and diff[1] <= 0 and diff[2] < 0:
        return
    log_odds = sum(x * w for x, w in zip(diff, weights, strict=True))
    # Require evidence against the original winner. Preserve the score slots.
    if log_odds > 0.9:
        a, b = hits[:2]
        a["score"], b["score"] = b["score"], a["score"]
        hits[:2] = [b, a]


def fit(rows, examples):
    samples = []
    for example in examples:
        pair = example["urls"][:2]
        if len(pair) != 2 or example["gold"] not in pair or not all(u in rows for u in pair):
            continue
        samples.append((delta(example["query"], [rows[u] for u in pair]), pair.index(example["gold"])))
    positives = sum(y for _, y in samples)
    if not 0 < positives < len(samples):
        raise ValueError("Need both correct and incorrect leaders")
    prior = math.log(positives / (len(samples) - positives))
    weights = [0.0] * 6
    for _ in range(160):
        grad = [-1.5 * w for w in weights]
        for x, y in samples:
            error = y - 1 / (1 + math.exp(-prior - sum(v * w for v, w in zip(x, weights, strict=True))))
            for i, v in enumerate(x):
                grad[i] += error * v
        weights = [w + 0.025 * g for w, g in zip(weights, grad, strict=True)]
    return [round(w, 6) for w in weights]


if __name__ == "__main__":
    import sys

    index, history, target = map(Path, sys.argv[1:])
    rows = {r["url"].rstrip("/"): r for r in map(json.loads, index.read_text().splitlines())}
    weights = fit(rows, json.loads(history.read_text()))
    with target.open("x") as f:
        json.dump(weights, f)
    print(weights)
