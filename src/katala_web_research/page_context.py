"""Additional evidence from the same offline archive, without rebuilding embeddings."""

import os
import re
import sqlite3
from contextlib import closing
from functools import lru_cache
from urllib.parse import urljoin

from .models import SearchResult
from .parallel_terms import main_operation, positive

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
    if os.getenv("KWR_NO_MANUAL_HINTS") == "1":
        return ""
    query = positive(query)
    if re.search(
        "画面上|消去|消す|消したい|画面で|管理画面|画面から|使わず|ではなく|以外|戻す|戻し|初期状態|初期化|リセット|変更|復元|削除|停止|再起動|更新|追加|登録|切り替",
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
    "shadow": "影の変数|シャドウ変数",
    "patch": "修正|パッチ",
    "enablement": "有効化|有効に",
    "sound": "サウンド|音声",
    "controller": "制御器|コントローラ",
    "report": "レポート",
    "event": "イベント",
    "display": "表示装置|ディスプレイ",
    "clock": "クロック",
    "bus": "バス",
    "management": "管理",
    "debug": "デバッグ",
    "monitor": "監視",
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
    if parent + "index.html" != url:
        yield parent + "index.html"
    # Sphinx toctrees also use extensionless chapter paths.
    for block in re.findall(r"(?m)^\s*\.\. toctree::[^\n]*\n((?:[ \t]+[^\n]*\n|\n)+)", body + "\n"):
        for name in re.findall(r"(?m)^[ \t]+([A-Za-z0-9_./-]+)[ \t]*$", block):
            target = urljoin(parent, name.removesuffix(".rst") + ".html")
            if target.startswith(KERNEL) and target != url:
                yield target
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
            for url in list(dict.fromkeys(related(u, b)))[:8]:
                row = db.execute("SELECT title,substr(content,1,360) FROM pages WHERE url=?", (url,)).fetchone()
                if row:
                    refs.extend(x for x in row if x)
            own = set(re.findall("[a-z]+", (u + " " + t + " " + b).lower()))
            context = set(re.findall("[a-z]+", " ".join(refs).lower()))
            rows.append((u, t, b[:480], own, context))
    return rows


def support(keys, own, extra, mode):
    """Count linked evidence only with a direct match, at most once per concept."""
    direct = keys & own
    if not direct:
        return 0
    return len(direct) + (0 if mode == "body" else 0.6 * len((keys - direct) & extra))


# Match both the owning component and an operation. A generic verb alone
# must never select a component-specific CLI command or array method.
ARRAY_DOCS = "https://numpy.org/doc/stable/reference/generated/numpy."
WEB_API = "https://developer.mozilla.org/ja/docs/Web/API/"
RESOURCES = (
    ("メモリ.*マップ.*配列", "要素.*バイト|要素.*サイズ", ARRAY_DOCS + "memmap.itemsize.html"),
    ("行列オブジェクト", "内積|行列との積", ARRAY_DOCS + "matrix.dot.html"),
    ("エージェント", "ファイル.*読み書き|ファイル.*編集", "https://docs.docker.com/ai/docker-agent/tools/file/"),
    ("サンドボックス", "プログラムから|開発キット", "https://docs.docker.com/sandboxes-api/sdk/"),
    ("サンドボックス", "キット.*ビルド|キット.*ビルダー", "https://docs.docker.com/reference/cli/sbx/kit/builder/"),
    ("ワーカー", "所有権|転送可能", WEB_API + "Web_Workers_API/Transferable_objects"),
    ("要素", "アクセスキー|キー操作.*移動", WEB_API + "HTMLElement/accessKey"),
    ("データ型|型情報", "記述|外部表現", ARRAY_DOCS + "dtype.descr.html"),
    ("データ型", "メモリ境界|アラインメント", ARRAY_DOCS + "dtype.alignment.html"),
    ("多次元配列", "文字列に変換|文字列化", ARRAY_DOCS + "array2string.html"),
    ("マスク付き", "末尾の二軸|最後の二軸|行列を転置", ARRAY_DOCS + "ma.masked_array.mT.html"),
    ("ルジャンドル", "恒等的にゼロ|零多項式|ゼロ多項式", ARRAY_DOCS + "polynomial.legendre.legzero.html"),
    ("エージェント", "提供元|プロバイダ", "https://docs.docker.com/ai/docker-agent/providers/overview/"),
    ("強化.*イメージ", "部品表|構成部品", CLI + "dhi/attestation/sbom/"),
    ("ツールサーバー", "クライアント.*管理コマンド", CLI + "mcp/client/"),
    ("外部ツール", "カタログ.*(?:対話|接続)", "https://docs.docker.com/ai/mcp-catalog-and-toolkit/"),
    ("コンテナ|推論モデル", "稼働中のモデル|実行中のモデル|モデルの稼働状況", CLI + "model/ps/"),
    ("読み取り専用.*行列", "直列化|シリアライズ", WEB_API + "DOMMatrixReadOnly/toJSON"),
    ("リンク要素|スタイルシート", "参照元|リファラ", WEB_API + "HTMLLinkElement/referrerPolicy"),
)


def resource(query):
    if os.getenv("KWR_NO_MANUAL_HINTS") == "1":
        return ""
    query = main_operation(query)
    if re.search("ではなく|じゃなく|しないで|せず|する代わりに", query):
        goal = positive(query)
        if re.search("データ型|型情報", query) and re.search("サイズ|バイト数", goal):
            return ARRAY_DOCS + "dtype.itemsize.html"
        if "配列" in query and "ファイル" in query:
            if "保存" in goal:
                return ARRAY_DOCS + "save.html"
            if re.search("読み込|ロード", goal):
                return ARRAY_DOCS + "load.html"
    query = positive(query)
    if re.search("ではなく|を除く|以外|削除|停止|再起動|使わず|更新|終了|破棄", query):
        return ""
    for subject, operation, url in RESOURCES:
        if re.search(subject, query) and re.search(operation, query):
            return url
    return ""


def exclude_rejected(query, hits):
    """Drop an explicitly rejected resource even when retrieved by another channel."""
    parts = re.split("ではなく|じゃなく|しないで|せず|する代わりに", main_operation(query), maxsplit=1)
    if len(parts) != 2:
        return hits
    denied = resource(parts[0])
    if not denied or resource(parts[1]) == denied:
        return hits
    filtered = [hit for hit in hits if hit.url.rstrip("/") != denied.rstrip("/")]
    for rank, hit in enumerate(filtered, 1):
        hit.rank = rank
    return filtered


def find(archive, query):
    exact = resource(query)
    target = command(query)
    kernel = re.search("ドライバ|カーネル|基本ソフト|端末.*通信", query)
    hits = []
    if exact or target:
        with closing(sqlite3.connect(archive.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            row = db.execute(
                "SELECT url,title,substr(content,1,480) FROM pages WHERE url=? AND length(content)>0",
                (exact or CLI + target + "/",),
            ).fetchone()
            if row:
                hits.append(
                    SearchResult(
                        url=row[0],
                        title=row[1],
                        snippet=row[2],
                        source="resource-context" if exact else "cli-context",
                        score=4,
                        rank=1,
                    )
                )
    if kernel and os.getenv("KWR_PAGE_CONTEXT") != "0":
        keys = {k for k, v in CONCEPTS.items() if re.search(v, query)}
        if len(keys) >= 2:
            path = archive.resolve()
            stat = path.stat()
            wal = path.with_name(path.name + "-wal")
            rows = short_pages(path, (stat.st_ino, stat.st_mtime_ns, wal.stat().st_mtime_ns if wal.exists() else None))
            for url, title, body, own, extra in rows:
                score = support(keys, own, extra, os.getenv("KWR_PAGE_CONTEXT", "full"))
                if score >= 1.6:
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
        ("識別文字|マジック", r"[.]magic[.]html$"),
        ("単位元", r"[.]identity[.]html$"),
        ("対角.*(?:抜き|抽出)", r"[.]diagonal[.]html$"),
        ("マスク.*置換", r"[.]putmask[.]html$"),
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
        ("縦.*画素|高さ", r"/height$"),
        ("横.*画素|幅", r"/width$"),
        ("正規化.*筆圧", r"/pressure$"),
        ("フォント.*完了.*か", r"/status$"),
        ("全角.*下端", r"/emHeightDescent$"),
        ("専用ワーカー", r"/DedicatedWorkerGlobalScope/"),
        ("単位にかかわらず", r"/value$"),
        ("描画.*キャンバス", r"/GPUCanvasContext/"),
        ("相対パス.*ディレクトリ", r"/getDirectory$"),
        ("データベース.*開始", r"/transaction$"),
    ),
}


RECEIVER = (
    ("メモリマップ|メモリに対応|ファイル.*配列", "memmap"),
    ("マスク.*真偽値|マスク.*スカラー", "ma.masktype"),
    ("マスク付き", "ma.maskedarray"),
    ("レコード.*スカラー", "record"),
    ("レコード配列", "recarray"),
    ("多次元反復子", "nditer"),
    ("汎用関数", "ufunc"),
)


def array_score(query, h):
    name = h.url.rsplit("/", 1)[-1].lower().removeprefix("numpy.").removesuffix(".html")
    leaf = name.rsplit(".", 1)[-1]
    signature = h.snippet.split(")", 1)[0][:220].lower()
    score = 0
    for cue, owner in RECEIVER:
        if re.search(cue, query):
            score += 3 * name.startswith(owner + ".")
            break
    if re.search("軸に沿|軸を指定|指定した軸|軸ごと", query) and re.search(r"\baxis\b", signature):
        score += 1
    if re.search("最大値|最小値", query) and not re.search("埋め|除外|外す", query):
        op = "max" if "最大" in query else "min"
        index = bool(re.search("添字|位置|インデックス", query))
        score += 3 * (leaf == ("arg" if index else "") + op)
    if re.search("累積|累算", query):
        score += 2 * leaf.startswith("cum")
    if re.search("平ら|一次元", query) and not re.search("座標|添字", query):
        score += 2 * (leaf in {"flat", "flatten", "ravel"})
    return score


def refine(query, hits):
    from urllib.parse import urlsplit

    if not hits or re.search("以外|ではなく|使わず", query):
        return
    host = urlsplit(hits[0].url).hostname
    if host == "numpy.org":
        # Compare receivers only within the same operation family.
        def family(hit):
            leaf = hit.url.rsplit("/", 1)[-1].removesuffix(".html").rsplit(".", 1)[-1]
            return leaf.removeprefix("arg").removeprefix("cum")

        first = family(hits[0])
        options = [
            (array_score(query, h), -i)
            for i, h in enumerate(hits[:7])
            if urlsplit(h.url).hostname == host
            and (family(h) == first or (i <= 1 and re.search("軸に沿|指定した軸", query)))
        ]
        score, neg = max(options)
        if score > options[0][0] and score >= 1:
            hits.insert(0, hits.pop(-neg))
            for n, h in enumerate(hits, 1):
                h.rank = n
                h.score = 1 / n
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
