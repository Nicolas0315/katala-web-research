"""Disambiguate operation form and output semantics on local official pages."""

import re
from contextlib import closing
from functools import lru_cache
from pathlib import Path

from . import api_intent, focus, title_index
from .archive import Archive
from .models import SearchResult
from .section_terms import generation

NUMPY = "https://numpy.org/doc/stable/reference/generated/numpy."
ARRAY_TERMS = focus.LEXICON + (
    ("上限|下限|範囲に収め", "clip limit"),
    ("絶対値", "absolute abs fabs"),
    ("符号", "sign negative positive"),
    ("剰余|余り", "remainder mod"),
    ("足し|加算", "add sum"),
    ("乗算|掛け", "multiply prod"),
    ("引き算|減算", "subtract"),
    ("平方根", "sqrt"),
    ("整数部分|切り捨て", "trunc fix floor"),
    ("四捨五入", "round around"),
    ("行と列|入れ替", "transpose swapaxes"),
    ("平ら|一次元に", "flatten ravel"),
    ("並び|順番", "order sort"),
    ("比較", "compare equal greater less"),
    ("超え|より大き", "greater"),
    ("より小さ", "less"),
    ("合成|縦に", "vstack"),
    ("横に", "hstack"),
    ("ゼロ|零", "zeros zero nonzero"),
    ("すべて一|全部一", "ones"),
    ("空の|未初期化", "empty"),
    ("次元を追加", "expand dims"),
    ("取り出|抜き出", "take extract"),
    ("等間隔", "arange linspace"),
    ("書き出|保存", "save savetxt"),
    ("復元|読み戻", "load"),
    ("ビット", "bitwise bit"),
    ("反転", "invert flip"),
    ("複製|コピー", "copy"),
    ("置き換", "replace put"),
    ("大小文字|大文字", "upper"),
    ("小文字", "lower"),
    ("空白", "strip space"),
    ("正弦", "sin"),
    ("余弦", "cos"),
    ("正接", "tan"),
    ("指数", "exp exponential"),
    ("共役", "conj conjugate"),
    ("内積", "inner dot vdot"),
    ("外積", "outer cross"),
    ("多項式", "poly polynomial"),
    ("次元数", "ndim"),
    ("実数|実部", "real isreal"),
)
MEDIA = (
    ("字幕|テキストトラック", "texttracks"),
    ("準備|読み込み具合", "readystate"),
    ("再生速度|再生レート", "playbackrate ratechange"),
    ("音量|消音", "volume muted volumechange"),
    ("再生位置|再生時間", "currenttime timeupdate"),
    ("長さ|総時間", "duration durationchange"),
    ("一時停止", "pause paused"),
    ("再生開始", "play playing"),
    ("再生終了|最後まで", "ended"),
    ("データ不足|バッファ待ち", "waiting"),
    ("読み込み開始", "loadstart"),
    ("読み込み失敗|エラー", "error"),
    ("シーク|頭出し", "seeking seeked"),
    ("動画トラック|映像トラック", "videotracks"),
    ("音声トラック", "audiotracks"),
)
EVENTS = (
    ("ダブルクリック|二回クリック", "dblclick"),
    ("右クリック", "contextmenu"),
    ("キーボード|キーを押", "keydown"),
    ("キーを離", "keyup"),
    ("貼り付", "paste"),
    ("コピー", "copy"),
    ("切り取", "cut"),
    ("スクロール", "scroll"),
    ("フォーカス", "focus focusin"),
    ("印刷", "beforeprint afterprint"),
    ("サイズ変更", "resize"),
    ("アニメーション", "animationstart animationend animationiteration animationcancel"),
    ("接続が切れ", "offline"),
    ("再接続", "online"),
    ("言語", "languagechange"),
)


@lru_cache(maxsize=2)
def descriptions(path: Path, version: tuple[int, int, int]) -> list[tuple[str, str, set[str], set[str], str]]:
    rows = []
    with closing(Archive(path, read_only=True)) as db:
        for url, title, body in db.conn.execute(
            "SELECT url,title,substr(content,1,1800) FROM pages WHERE url>=? AND url<? ORDER BY url",
            (NUMPY, NUMPY[:-1] + "/"),
        ):
            name = url[len(NUMPY) :].removesuffix(".html").split(".")
            if title == "Redirection":
                continue
            signature = body.partition("(")[2].partition(")")[0].lower()
            returns = body.partition("Returns")[2].split("See also")[0][:180].lower()
            flags = set()
            if "ma" in name:
                flags.add("mask")
            if "ndarray" in name or "MaskedArray" in name:
                flags.add("method")
            for arg in ("axis", "out", "keepdims", "dtype", "where"):
                if re.search(r"\b" + arg + r"\b", signature):
                    flags.add(arg)
            rows.append((url, title, focus.tokens(name[-1]), flags, returns))
    return rows


def numpy_pages(db: Archive, q: str) -> list[SearchResult]:
    terms = focus.words(q, ARRAY_TERMS) - {"ma", "mask", "masked"}
    if not terms or db.conn.in_transaction:
        return []
    path = db.path.resolve()
    if title_index._pending(path):
        return []
    version = generation(path)
    docs = descriptions(path, version)
    if generation(path) != version or title_index._pending(path):
        return []
    masked = bool(re.search("マスク|欠損|欠測|無効な値", q))
    method = bool(re.search("メソッド|自身を|その場で|インプレース", q))
    args = focus.words(
        q,
        (
            ("行ごと|列ごと|軸|各行|各列", "axis"),
            ("次元を保|次元を維持", "keepdims"),
            ("出力先", "out"),
            ("条件|場所だけ", "where"),
            ("型を指定", "dtype"),
        ),
    )
    outputs = focus.words(
        q,
        (
            ("真偽|判定", "bool boolean"),
            ("整数|個数", "int integer"),
            ("添字|位置", "indices index"),
            ("浮動小数", "float"),
        ),
    )
    choices = []
    for u, t, name, flags, returns in docs:
        overlap = len(name & terms)
        if not overlap:
            continue
        score = 4 * overlap + 2 * len(args & flags) + 2 * int(any(x in returns for x in outputs))
        score += (5 if masked else 1) if masked == ("mask" in flags) else -5
        score += (4 if method else 1) if method == ("method" in flags) else -3
        if score > 0:
            choices.append((min(14, score), u, t))
    return focus.ranked(choices)


def event_intent(q: str) -> bool:
    if re.search("イベント.*(取得|調べ|読み取|参照|取り出|知りたい|確認)", q) and not re.search(
        "通知を受け|検出|監視|購読|発生したら", q
    ):
        return False
    return bool(re.search("通知|イベント|検出|たび|瞬間|発生|監視|ときに|時に|に応じて", q)) and not re.search(
        "通知せず|イベントを使わず|通知なし", q
    )


def mdn(db: Archive, q: str) -> list[SearchResult]:
    event = event_intent(q)
    media = bool(re.search("動画|映像|音声|メディア|再生|字幕", q))
    leaves = focus.words(q, MEDIA) if media else focus.words(q, EVENTS) if event else set()
    names = {name for pattern, name in focus.FAMILIES if re.search(pattern, q)}
    if media:
        names.add("HTMLMediaElement")
    if event and leaves and not media:
        names.update(("Window", "Element", "Document"))
    choices = {
        h.url: (h.metadata["focus_bonus"], h.url, h.title)
        for h in focus.families(db, q)
        if h.url.endswith("_event") == event
    }
    for name in sorted(names) if leaves else ():
        prefix = api_intent.ROOT + name + "/"
        for u, t in db.conn.execute("SELECT url,title FROM pages WHERE url>=? AND url<?", (prefix, prefix[:-1] + "0")):
            if u.endswith("_event") == event and u[len(prefix) :].removesuffix("_event").lower() in leaves:
                choices[u] = (14, u, t)
    return focus.ranked(list(choices.values()))


def retrieve(db: Archive, key: str, q: str) -> list[SearchResult]:
    if key == "numpy":
        return numpy_pages(db, q)
    if key in ("mdn", "javascript", "ブラウザ"):
        return mdn(db, q)
    return focus.retrieve(db, key, q)
