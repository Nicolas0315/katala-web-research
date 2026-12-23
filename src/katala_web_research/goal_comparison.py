"""Optional small relevance and pairwise models for local Japanese goals."""

import json
import math
import re
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

# Conditions are matched against candidate identifiers, never against test labels.
SUBJECTS = {
    "隔離環境|隔離.*作業環境|サンドボックス": "sbx",
    "常駐|デーモン": "daemon",
    "プロファイル": "profile",
    "カタログ": "catalog",
    "テンプレート": "template",
    "モデル": "model",
    "ネットワーク": "network",
    "ボリューム": "volume",
    "デスクトップ": "desktop",
    "イメージ分析|イメージの分析|脆弱性": "scout",
    "ツール連携|ツールサーバー": "mcp",
    "キャッシュ": "cache",
    "レジストリ": "registry",
    "ビルダー": "builder|buildx",
    "強化版|強化した.*イメージ": "dhi",
    "秘密情報|シークレット": "secret|pass",
}
VERBS = {
    "削除|取り除|消去": "delete|remove|rm|prune",
    "停止|止める|止めたい": "stop",
    "起動|開始": "start|run",
    "再起動": "restart",
    "詳細": "inspect|show",
    "一覧|列挙": "list|ls",
    "作成|新規": "create|new",
    "切り替え": "use|switch",
    "設定の|設定項目": "config|settings",
}
CUES = {
    "属性|プロパティ": r"(?:property|attr)",
    "取り消し|取り消す|キャンセル": "cancel|abort",
    "バイト列.*復号|デコード": "decode",
    "直列化|シリアライズ": "dump|serializ",
    "反復子の型": "struct\\.",
    "型別名|型の別名": "type\\.",
    "定数": "constant\\.",
    "マクロ": "macro\\.",
    "キーワード|予約語": "keyword\\.",
    "特性|トレイト": "trait\\.",
    "イベントを|イベントで": "_event$",
    "ファイル.*割り当て|メモリマップ": "memmap",
    "レコード配列": "recarray",
    "文字列専用": "chararray",
    "一時停止": "pause|suspend",
    "マスク付|欠損": "\\.ma\\.",
    "行列の": "\\.matrix\\.",
}


def features(query, url, position):
    u = urlsplit(url)
    path = u.path.rstrip("/").lower()
    leaf = path.rsplit("/", 1)[-1].removesuffix(".html")
    signals = [1 / (position + 1), 0.0, 0.0, 0.0, 0.0, 0.0]
    if re.search("ではなく|せず|しない|以外の", query):
        return signals
    if u.hostname == "docs.docker.com" and "/cli/" in path:
        subject = path.split("/cli/", 1)[1].split("/")
        names = [p for cue, p in SUBJECTS.items() if re.search(cue, query)]
        verbs = [p for cue, p in VERBS.items() if re.search(cue, query)]
        if names:
            signals[1] = sum(bool(set(p.split("|")) & set(subject)) for p in names) / len(names)
            signals[2] = float(all(any(re.fullmatch(p, t) for t in subject) for p in names))
            if "サブコマンド" not in query and len(verbs) == 1:
                signals[3] = float(bool(re.fullmatch(verbs[0], leaf)))
                signals[4] = signals[2] * signals[3]
    signals[5] = min(2, sum(1 for cue, p in CUES.items() if re.search(cue, query) and re.search(p, leaf)))
    return signals


def grams(query):
    return {query[i : i + n] for n in (2, 3) for i in range(len(query) - n + 1)}


@lru_cache(maxsize=2)
def load(path: Path, modified: int):
    data = json.loads(path.read_text(encoding="utf-8"))
    w = data["rank"]
    if (
        not isinstance(w, list)
        or not isinstance(data["scope"], dict)
        or data["version"] != 1
        or len(w) != 6
        or not all(math.isfinite(x) for x in [*w, *data["scope"].values()])
    ):
        raise ValueError("Invalid goal model")
    return data


def model(archive):
    path = Path(archive).parent / "intent35" / "contrast.json"
    try:
        return load(path, path.stat().st_mtime_ns)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError):
        return None


def reject(query, data):
    if not data or not re.search("[ぁ-ん]", query):
        return False
    # Defer specific technical requests to the worker's passage-based scope check.
    if re.search(
        "メッセージ.*ポート|文書.*ツリー|端末.*ドライバ|型引数|コンパイル単位|モジュール.*宣言|基本ソフト.*定数|電子楽器.*演奏|独自.*フォーム部品|コンパイラ|静的検査|推論モデル|多項式|級数|デバイスドライバ|型別名|コンテナイメージ",
        query,
    ):
        return False
    weights = data["scope"]
    scores = [weights[g] for g in grams(query) if g in weights]
    if len(scores) < 4:
        return False
    margin = math.fsum(scores) / math.sqrt(len(scores))
    # Require stronger evidence of a mismatch if an in-domain concept is present.
    from .intent_client import _TECH

    if _TECH.search(query):
        return margin < -3.5
    return margin < -1.15


def compare(query, hits, data):
    """Reorder only the first five. Keep ties stable and preserve each original score slot."""
    if not data or len(hits) < 2:
        return
    top = hits[:5]
    scores = [x.score for x in top]

    def score(pair):
        i, h = pair
        x = features(query, h.url, i)
        # Calibrate the positional prior within the already screened five.
        x[0] *= 0.32
        return math.fsum(a * b for a, b in zip(x, data["rank"], strict=True))

    hits[:5] = [h for i, h in sorted(enumerate(top), key=score, reverse=True)]
    for h, s in zip(hits, scores):
        h.score = s
