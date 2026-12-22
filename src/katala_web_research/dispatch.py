"""Small, archive-verified operation expansions for the P25 ranking path."""

import re

from . import api_intent, operation_match
from .archive import Archive
from .models import SearchResult

# Only expand operations where a specific combination is more informative than the verb alone.
RUST = (
    ("比較できない|半順序|部分順序", "cmp/trait.PartialOrd"),
    ("全順序|どの二値でも", "cmp/trait.Ord"),
    ("循環|回り込|ラップアラウンド", "num/struct.Wrapping"),
    ("飽和|上限.*とど|限界.*止め", "num/struct.Saturating"),
    ("一度だけ|一回だけ|初回", "sync/struct.OnceLock cell/struct.OnceCell sync/struct.LazyLock cell/struct.LazyCell"),
    ("排他|ロック", "sync/struct.Mutex sync/struct.RwLock sync/struct.MutexGuard"),
    ("経過時間|単調増加", "time/struct.Instant time/struct.Duration"),
    ("生存期間|スコープ.*スレッド", "thread/fn.scope thread/struct.Scope"),
    ("ハッシュ表|連想配列", "collections/struct.HashMap collections/struct.BTreeMap"),
    ("重複を除|和集合|積集合", "collections/struct.HashSet collections/struct.BTreeSet"),
    ("文字コード|バイト列.*文字列", "str/fn.from_utf8 string/struct.FromUtf8Error string/struct.String"),
    ("相対パス|絶対パス|パスの", "path/struct.Path path/struct.PathBuf fs/fn.canonicalize"),
)
MDN = (
    (
        "小窓|ピクチャーインピクチャー|別窓.*動画",
        "Document/pictureInPictureEnabled Document/pictureInPictureElement HTMLVideoElement/requestPictureInPicture Document/exitPictureInPicture",
    ),
    (
        "領域外|ポインタ.*捕|指が.*外",
        "Element/setPointerCapture Element/releasePointerCapture Element/hasPointerCapture",
    ),
    ("裏のタブ|非表示|タブ.*隠|可視状態", "Document/visibilityState Document/hidden Document/visibilitychange_event"),
    ("読み込み.*段階|読込状態", "Document/readyState Document/readystatechange_event"),
    (
        "全画面|画面いっぱい",
        "Element/requestFullscreen Document/fullscreenElement Document/exitFullscreen Document/fullscreenchange_event",
    ),
    (
        "選択範囲|文字.*選択",
        "Document/getSelection Window/getSelection Document/selectionchange_event Selection/getRangeAt",
    ),
    (
        "再生|字幕|動画",
        "HTMLMediaElement/playbackRate HTMLMediaElement/ratechange_event HTMLMediaElement/timeupdate_event HTMLMediaElement/textTracks HTMLMediaElement/currentTime HTMLMediaElement/readyState",
    ),
)
ARRAY = (
    ("少なくとも一|一つでも|いずれか", "any"),
    ("全部.*真|すべて.*真", "all"),
    ("ゼロ以外|非ゼロ", "nonzero count_nonzero"),
    ("結合|連結", "concatenate stack hstack vstack"),
    ("取り除|削除", "delete squeeze"),
    ("入れ替|転置", "transpose swapaxes"),
    ("並べ替|整列", "sort argsort"),
    ("平均", "mean average"),
    ("合計|総和", "sum cumsum"),
    ("最大値", "max argmax"),
    ("最小値", "min argmin"),
    ("欠損|マスク", "ma.masked_array ma.masked_where"),
)


def expand(db: Archive, key: str, q: str) -> list[SearchResult]:
    urls: dict[str, int] = {}
    rows = []
    if key == "numpy":
        masked = bool(re.search("マスク|欠測|欠損", q))
        method = bool(re.search("メソッド|自身を|その場で", q))
        if masked or method:
            for hit in operation_match.numpy_pages(db, q):
                urls[hit.url] = int(hit.metadata["focus_bonus"])
        for pat, terms in ARRAY:
            if re.search(pat, q):
                for name in terms.split():
                    for form in ("", "ma.", "ndarray."):
                        if "." in name and form:
                            continue
                        urls.setdefault(operation_match.NUMPY + form + name + ".html", 0)
    elif key == "rust":
        for pat, terms in RUST:
            if re.search(pat, q):
                for term in terms.split():
                    urls["https://doc.rust-lang.org/std/" + term + ".html"] = 0
    elif key in ("mdn", "javascript", "ブラウザ"):
        for pat, terms in MDN:
            if re.search(pat, q):
                for term in terms.split():
                    urls[api_intent.ROOT + term] = 0
        if operation_match.event_intent(q) or re.search("音声|動画|再生|字幕", q):
            for hit in operation_match.mdn(db, q):
                urls[hit.url] = int(hit.metadata["focus_bonus"])
    if not urls:
        return []
    placeholders = ",".join("?" for _ in urls)
    for url, title in db.conn.execute(
        f"SELECT url,title FROM pages WHERE url IN ({placeholders}) ORDER BY url", tuple(urls)
    ):
        rows.append(SearchResult(url=url, title=title, source="operation", metadata={"operation_bonus": urls[url]}))
    rows.sort(key=lambda h: -h.metadata["operation_bonus"])
    for i, h in enumerate(rows, 1):
        h.rank = i
    return rows


def contenders(pool: list[SearchResult], limit: int) -> list[SearchResult]:
    """Retain the original shortlist and fill additional slots from the entire CPU pool."""
    from .diverse import contenders as original

    chosen = original(pool, min(5, limit))
    used = {h.url for h in chosen}

    def utility(h: SearchResult) -> float:
        m = h.metadata
        ranks = m["engine_ranks"]
        agreement = sum(1 / (r**0.5) for r in ranks.values())
        return (
            0.35 * h.score
            + 2 * agreement
            + 0.35 * m.get("operation_bonus", 0)
            + 2 * m.get("rescued", False)
            + m.get("vector_support", 0)
            - 2 * m.get("constraint_conflict", 0)
        )

    rest = sorted((h for h in pool if h.url not in used), key=lambda h: -utility(h))
    return chosen + rest[: max(0, limit - len(chosen))]
