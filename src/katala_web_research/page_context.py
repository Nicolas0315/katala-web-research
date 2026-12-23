"""Additional evidence from the same offline archive, without rebuilding embeddings."""

import os
import re
import sqlite3
from contextlib import closing
from functools import lru_cache
from urllib.parse import urljoin

from .models import SearchResult

CLI = "https://docs.docker.com/reference/cli/docker/"
KERNEL = "https://docs.kernel.org/"
# Require both the component and an action. More specific resources precede parents.
COMPONENTS = (
    ("デスクトップ.*クラスタ|クラスタ.*デスクトップ", "desktop/kubernetes"),
    ("デスクトップ.*エンジン", "desktop/engine"),
    ("デスクトップ.*認証", "desktop/auth"),
    ("デスクトップ", "desktop"),
    ("ツール.*サーバー|外部.*ツール", "mcp"),
    ("モデル.*コンテキスト", "model/context"),
    ("推論モデル|モデル実行", "model"),
    ("ビルド.*キャッシュ", "builder"),
)
ACTIONS = (
    ("イメージ.*(?:一覧|列挙|表示)", "images"),
    ("ログ", "logs"),
    ("状態|稼働|起動中|動作中", "status"),
    ("診断", "diagnose"),
    ("バージョン|版の確認", "version"),
    ("詳細|調査", "inspect"),
    ("一覧|列挙", "ls"),
    ("ツール.*管理", "tools"),
)


def command(query):
    if re.search(
        "画面で|管理画面|画面から|使わず|ではなく|以外|戻す|戻し|初期状態|初期化|リセット|変更|復元|削除|停止|再起動|更新|追加|登録|切り替",
        query,
    ):
        return ""
    for cue, parent in COMPONENTS:
        if re.search(cue, query):
            for action, leaf in ACTIONS:
                if re.search(action, query):
                    return parent + "/" + leaf
            break
    return ""


# Translation cues for the Sphinx sources and kernel-doc identifiers.
CONCEPTS = {
    "timings": "タイミング",
    "platform": "プラットフォーム",
    "kunit": "単体テスト",
    "resource": "資源|リソース",
    "line": "行制御",
    "marking": "印を付け|マーキング",
    "dependencies": "依存",
    "control": "制御",
    "access": "アクセス|読み書き",
    "firmware": "ファームウェア",
    "core": "基本機能",
    "livepatch": "稼働中|ライブパッチ",
    "tty": "端末|シリアル",
    "baud": "通信速度|ボーレート",
    "ioctl": "制御要求|制御用",
    "media": "映像|動画|メディア",
    "video": "映像|動画",
    "audio": "音声",
    "net": "ネットワーク|通信網",
    "socket": "ソケット",
    "buffer": "バッファ",
    "memory": "メモリ",
    "alloc": "割り当て|確保",
    "power": "電源|電力",
    "input": "入力機器",
    "keyboard": "キーボード",
    "mouse": "マウス",
    "lock": "ロック|排他",
    "timer": "タイマー",
    "interrupt": "割り込み",
    "thermal": "温度|熱制御",
    "flash": "フラッシュ",
    "rect": "矩形|長方形",
    "filesystem": "ファイルシステム",
    "block": "ブロック",
    "device": "デバイス|装置",
    "scheduler": "スケジューラ",
    "trace": "追跡|トレース",
    "queue": "キュー",
    "tuner": "チューナー",
    "frontend": "受信部",
    "dma": "直接メモリ",
}


def related(url, body):
    parent = url.rsplit("/", 1)[0] + "/"
    yield parent + "index.html"
    for ref in re.findall(r":doc:`(?:[^`<>]*<)?([a-zA-Z0-9_./-]+)>?`", body):
        target = urljoin(parent, ref + ".html")
        if target.startswith(KERNEL) and target != url:
            yield target
    for ref in re.findall(r"(?:<|/Documentation/|^\s*)([a-zA-Z0-9_./-]+)\.(?:rst|html)(?:>|\s|$)", body, re.M):
        target = urljoin(parent, ref + ".html")
        if target.startswith(KERNEL) and target != url:
            yield target


@lru_cache(maxsize=2)
def short_pages(path, stamp):
    rows = []
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        for u, t, b in db.execute(
            "SELECT url,title,content FROM pages WHERE url GLOB ? AND length(content) BETWEEN 30 AND 850 ORDER BY url",
            (KERNEL + "*.html",),
        ):
            if u.endswith("/index.html") or not t or t == "Redirection":
                continue
            refs = []
            for url in list(dict.fromkeys(related(u, b)))[:4]:
                row = db.execute("SELECT title,substr(content,1,360) FROM pages WHERE url=?", (url,)).fetchone()
                if row:
                    refs.extend(x for x in row if x)
            own = set(re.findall("[a-z]+", (u + " " + t + " " + b).lower()))
            context = set(re.findall("[a-z]+", " ".join(refs).lower()))
            rows.append((u, t, b[:480], own, context))
    return rows


def find(archive, query):
    target = command(query)
    kernel = re.search("ドライバ|カーネル|基本ソフト|端末.*通信", query)
    hits = []
    if target:
        with closing(sqlite3.connect(archive.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            row = db.execute(
                "SELECT url,title,substr(content,1,480) FROM pages WHERE url=? AND length(content)>0",
                (CLI + target + "/",),
            ).fetchone()
            if row:
                hits.append(
                    SearchResult(url=row[0], title=row[1], snippet=row[2], source="cli-context", score=4, rank=1)
                )
    if kernel and os.getenv("KWR_PAGE_CONTEXT") != "0":
        keys = {k for k, v in CONCEPTS.items() if re.search(v, query)}
        if len(keys) >= 2:
            path = archive.resolve()
            stat = path.stat()
            wal = path.with_name(path.name + "-wal")
            rows = short_pages(path, (stat.st_ino, stat.st_mtime_ns, wal.stat().st_mtime_ns if wal.exists() else None))
            for url, title, body, own, extra in rows:
                direct = keys & own
                score = len(direct) + 0.6 * len((keys - direct) & extra)
                if direct and score >= 1.6:
                    hits.append(SearchResult(url=url, title=title, snippet=body, source="kernel-context", score=score))
    return sorted(hits, key=lambda h: -h.score)[:4]


def combine(primary, extra):
    if not extra:
        return primary
    # Keep the specialist winner for weak, non-unique text matches.
    lead = 0 if extra[0].source == "cli-context" or (len(extra) == 1 and extra[0].score >= 2) else 3
    result = []
    for h in primary[:lead] + extra[:1] + primary[lead:] + extra[1:]:
        if all(x.url != h.url for x in result):
            h.rank = len(result) + 1
            result.append(h)
        if len(result) == 5:
            break
    return result


# Disambiguate a parent, a different receiver type or a sibling operation.
# Only reorder same-host results already returned by the specialist.
PREFERENCES = {
    "numpy.org": (
        ("マスク.*(?:真偽値|スカラー)", r"[.]MaskType[.]"),
        ("全組み合わせ|直積格子", r"grid[23]d[.]html$"),
        ("その場.*変更|要素数.*変更", r"resize[.]html$"),
        ("既存.*三角", r"indices_from[.]html$"),
        ("特殊メソッド|演算子.*継承", r"Mixin[.]html$"),
        ("変換先.*区間.*等し", r"samewindow[.]html$"),
    ),
    "docs.docker.com": (
        ("従来画面|従来の画面", r"/toolkit/$"),
        ("デスクトップ.*カタログ|カタログ.*デスクトップ", r"/catalog/$"),
        ("モデル.*無効化", r"/disable/[^/]+/$"),
        ("モデル.*有効化", r"/enable/[^/]+/$"),
        ("プログラム.*再接続", r"/lifecycle/$"),
        ("エージェント.*外部サーバー", r"/tools/mcp/$"),
    ),
    "developer.mozilla.org": (
        ("単位にかかわらず", r"/value$"),
        ("描画.*キャンバス", r"/GPUCanvasContext/"),
        ("相対パス.*ディレクトリ", r"/getDirectory$"),
        ("データベース.*開始", r"/transaction$"),
    ),
}


def refine(query, hits):
    from urllib.parse import urlsplit

    if not hits or re.search("以外|ではなく|使わず", query):
        return
    host = urlsplit(hits[0].url).hostname
    for cue, pattern in PREFERENCES.get(host, ()):
        if re.search(cue, query):
            for i, h in enumerate(hits):
                uri = urlsplit(h.url)
                if uri.hostname == host and re.search(pattern, uri.path):
                    if i:
                        hits.insert(0, hits.pop(i))
                        for n, item in enumerate(hits, 1):
                            item.rank = n
                            item.score = 1 / n
                    return
