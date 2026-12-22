"""Local technical vocabulary and product-scoped document retrieval."""

import os
import re
import unicodedata
from functools import lru_cache
from urllib.parse import unquote

from .archive import Archive
from .concepts import concepts
from .domain_terms import domain_terms
from .models import SearchResult
from .technical import terms

IDENT = re.compile(r"[a-zA-Z][a-zA-Z0-9]*(?:[._-][a-zA-Z0-9]+)*")
PRODUCTS = {
    "cargo": "doc.rust-lang.org/cargo/",
    "tokio": "tokio.rs/",
    "rust": "doc.rust-lang.org/",
    "git": "git-scm.com/docs/",
    "numpy": "numpy.org/doc/",
    "fastapi": "fastapi.tiangolo.com/",
    "python": "docs.python.org/",
    "react": "ja.react.dev/",
    "docker": "docs.docker.com/",
    "dockerfile": "docs.docker.com/",
    "kubernetes": "kubernetes.io/",
    "k8s": "kubernetes.io/",
    "nginx": "nginx.org/en/docs/",
    "linux": "docs.kernel.org/",
    "mdn": "developer.mozilla.org/",
    "javascript": "developer.mozilla.org/",
    "css": "developer.mozilla.org/",
    "ブラウザ": "developer.mozilla.org/",
}
# Terms translate concepts, not document IDs. Keep user-supplied identifiers intact.
LEXICON = {
    "永続ボリューム要求": "persistent volumes",
    "ボリューム要求": "persistent volumes",
    "固有ベクトル": "linalg eig",
    "ブール": "boolean",
    "パーセンタイル": "percentile",
    "次元削減": "squeeze",
    "次元を削除": "squeeze",
    "軸を交換": "swapaxes",
    "平坦化": "flatten",
    "等間隔": "linspace",
    "重複しない": "unique",
    "重複を除": "unique",
    "乱数生成器": "generator",
    "条件に応じ": "where",
    "欠損値": "nan",
    "等差": "arange",
    "軸に沿って連結": "concatenate",
    "新しい軸": "stack",
    "データクラス": "dataclasses",
    "キュー": "queue",
    "コレクション": "collections",
    "デコレーター": "decorator",
    "関数の結果": "functools",
    "出現回数": "collections",
    "高階関数": "functools",
    "モック": "mock",
    "スレッドプール": "concurrent futures",
    "ロギング": "logging",
    "アクセスログ": "log",
    "基本認証": "auth basic",
    "名前解決": "resolver",
    "ボンディング": "bonding",
    "テイント": "taint",
    "容認": "toleration",
    "連立": "linalg solve",
    "固有値": "linalg eig",
    "標準偏差": "std",
    "分散": "var",
    "中央値": "median",
    "累積和": "cumsum",
    "内積": "dot",
    "逆行列": "linalg inv",
    "キーと値": "entries",
    "セレクターに一致": "queryselector",
    "監視": "observer",
    "クリック": "click",
    "非同期通信": "fetch",
    "通知": "notification",
    "頻度": "limit_req",
    "接続数": "limit_conn",
    "認証情報": "credentials",
    "カスタムヘッダー": "header params",
    "ヘッダーパラメータ": "header params",
    "依存性": "dependencies",
    "注入": "dependencies",
    "ファイルに分割": "bigger applications",
    "ヒープ": "heapq",
    "二分探索": "bisect",
    "ユニットテスト": "unittest",
    "単体テスト": "unittest",
    "標準ライブラリ": "library",
    "環境変数": "environment variables",
    "シリアライズ": "pickle",
    "永続ボリューム": "persistent volumes",
    "死活": "probes",
    "自動スケール": "autoscaling",
    "ノード選択": "assign pods nodes",
    "サイドカー": "sidecar containers",
    "ジョブ": "jobs",
    "負荷分散": "upstream",
    "エラーページ": "error_page",
    "リバースプロキシ": "proxy",
    "仮想ホスト": "server names",
    "暗号化通信": "ssl",
    "実行中": "running",
    "ビルド引数": "build variables",
    "ビルドコンテキスト": "context",
    "ユーザー定義": "user defined",
    "ルートレス": "rootless",
    "起動順序": "startup order",
    "子プロセス": "subprocess",
    "別のコマンド": "subprocess",
    "例外処理": "exceptions",
    "設定ファイル": "config",
    "列挙型": "enum",
    "作業ディレクトリ": "cwd",
    "経過時間": "time",
    "時差": "timezone",
    "日付と時刻": "datetime",
    "コマンド実行": "subprocess",
    "同期処理": "synchronization",
    "非同期関数": "async",
    "非同期タスク": "spawning",
    "排他制御": "mutex",
    "読み書き": "io",
    "送受信": "channels",
    "複数の処理": "concurrency",
    "ハンドラ": "handler",
    "標準入力": "stdin",
    "エンコード": "encoding",
    "バイト列": "bytes",
    "アドレス": "address",
    "プロセス間通信": "ipc",
    "ルート": "root",
    "フォームデータ": "form",
    "クエリ文字列": "query",
    "ファイルアップロード": "request files",
    "エンドポイント": "endpoint",
    "デコレータ": "decorator",
    "セキュリティ": "security",
    "ミドルウェア": "middleware",
    "バリデーション": "validation",
    "ステータスコード": "status code",
    "セッション": "session",
    "セレクター": "selector",
    "余白": "margin",
    "折り返し": "wrap",
    "変数": "variables",
    "画面幅": "media queries",
    "画像": "image",
    "フォント": "font",
    "カスタム": "custom",
    "ローカルストレージ": "localStorage",
    "キャンセル": "abort",
    "可視性": "visibility",
    "ソート": "sort",
    "抽出": "filter",
    "スライス": "slice",
    "結合": "join",
    "検索": "search",
    "線形": "linear",
    "転置": "transpose",
    "最大値": "max",
    "最小値": "min",
    "データの型": "dtype",
    "多次元": "multidimensional",
    "形を変え": "reshape",
    "入れ替え": "swap",
    "反復": "iteration",
    "外部プロセス": "subprocess",
    "標準出力": "subprocess",
    "ディレクトリ操作": "pathlib",
    "コマンドライン": "argparse",
    "内包表記": "comprehensions",
    "連想配列": "dict",
    "仮想環境": "venv",
    "バイナリ": "binary",
    "アーカイブ": "archive",
    "正規化": "normalize",
    "非同期処理": "asyncio",
    "プロファイル": "profile",
    "性能計測": "timeit",
    "タイマー": "timer",
    "引数解析": "argparse",
    "ボリューム": "volume",
    "コンテナー": "container",
    "ヘルス": "health",
    "オーバーレイ": "overlay",
    "ビルダー": "builder",
    "マウント": "mount",
    "タグ": "tag",
    "デーモン": "daemon",
    "ミラー": "mirror",
    "クリーンアップ": "prune",
    "エクスポート": "export",
    "レイヤー": "layers",
    "無効化": "disable",
    "起動順": "startup order",
    "永続": "persistent",
    "公開": "publish",
    "レプリカ": "replicas",
    "サービス": "service",
    "構成": "configuration",
    "設定": "config",
    "スケール": "scaling",
    "自動拡張": "autoscaling",
    "名前空間": "namespace",
    "スケジュール": "scheduling",
    "デプロイ": "deployment",
    "割り当て": "assign",
    "セレクタ": "selector",
    "ラベル": "labels",
    "ルーティング": "routing",
    "バッファ": "buffer",
    "静的": "static",
    "認可": "authorization",
    "非同期": "async",
    "レスポンス": "response",
    "リクエスト": "request",
    "接続": "connection",
    "ヘッダ": "header",
    "マルチパート": "multipart",
    "コンテキスト": "context",
    "入力検証": "validation",
    "コンポーネント": "component",
    "イベントループ": "event loop",
    "タイムゾーン": "timezone",
    "条件分岐": "conditional",
    "型変換": "casting",
    "引き算": "subtract",
    "形状変更": "reshape",
    "統計": "statistics",
    "データ型": "dtype",
    "並べ替え": "sort",
    "マスク": "mask",
    "行列積": "matmul",
    "線形代数": "linalg",
    "次元追加": "expand_dims",
    "入出力": "io",
    "ファイルに保存": "io",
    "起動時": "boot",
    "起動パラメータ": "kernel parameters",
    "起動引数": "kernel parameters",
    "ネットワーク": "network",
    "ソケット": "socket",
    "ファイアウォール": "firewall",
    "スワップ": "swap",
    "トレース": "trace",
    "電源管理": "power",
    "デバッグ": "debugging",
    "キャッシュ削除": "drop caches",
    "割込み": "interrupt",
    "所有権": "ownership",
    "借用": "borrowing",
    "配列": "array",
    "正規表現": "regex",
    "型ヒント": "typing",
    "パス": "path",
    "関数": "functions",
    "スケジューラ": "scheduler",
    "ベクタ": "vector",
    "入門": "tutorial",
    "参照": "reference",
    "キャッシュ": "cache",
    "永続化": "volume",
    "バインドマウント": "bind mounts",
    "コンテナ": "container",
    "マルチステージ": "multi stage",
    "イメージ": "image",
    "ビルド": "build",
    "ブリッジ": "bridge",
    "ヘルスチェック": "healthcheck",
    "ログ": "logs",
    "起動": "start",
    "シェル": "exec",
    "停止": "stop",
    "ポート": "port",
    "レジストリ": "registry",
    "再起動": "restart",
    "シークレット": "secrets",
    "削除": "remove",
    "リソース制限": "resource constraints",
    "チャネル": "channels",
    "タスク": "spawning",
    "ストリーム": "streams",
    "共有": "shared state",
    "フレーム": "framing",
    "タイムアウト": "timeout",
    "ロック": "mutex",
    "クエリパラメータ": "query params",
    "パスパラメータ": "path params",
    "リクエストボディ": "body",
    "バックグラウンド": "background tasks",
    "テスト": "testing",
    "依存関係": "dependencies",
    "認証": "authentication",
    "ファイル": "files",
    "フォーム": "form",
    "ヘッダー": "header",
    "エラー": "errors",
    "パスワード": "password",
    "クッキー": "cookie",
    "プロキシ": "proxy",
    "リダイレクト": "rewrite",
    "圧縮": "gzip",
    "証明書": "ssl",
    "ロードバラン": "upstream",
    "アクセス制御": "access",
    "制限": "limit",
    "メモリ": "memory",
    "予約": "reservation",
    "ファイルシステム": "filesystems",
    "パッチ": "patches",
    "カーネル": "kernel",
    "プロセス": "process",
    "ドライバ": "driver",
    "割り込み": "irq",
    "仮想化": "virtualization",
    "ページ": "page",
    "ブロードキャスト": "broadcasting",
    "コピー": "copies",
    "ビュー": "views",
    "次元": "dimensions",
    "型": "types",
    "構造化配列": "structured arrays",
    "インデックス": "indexing",
    "形状": "shape",
    "行列": "matrix",
    "乱数": "random",
    "生成": "creation",
    "連結": "concatenate",
    "保存": "save",
    "読み込み": "load",
    "合計": "sum",
    "平均": "mean",
    "日付": "datetime",
    "時刻": "time",
    "一時ファイル": "tempfile",
    "圧縮ファイル": "zipfile",
    "辞書": "dict",
    "例外": "exceptions",
    "リスト": "list",
    "並列": "concurrent",
    "引数": "arguments",
    "文字列": "string",
    "スレッド": "threading",
    "ディレクトリ": "directory",
    "サブプロセス": "subprocess",
    "外部コマンド": "subprocess",
    "変換": "convert",
    "暗号化": "encryption",
    "ハッシュ": "hashlib",
    "列挙": "enum",
    "イベント": "event",
    "要素": "element",
    "画面": "viewport",
    "非表示": "visibility",
    "通信": "fetch",
    "配色": "color",
    "位置": "position",
    "背景": "background",
    "幅": "width",
    "高さ": "height",
    "ブラウザ": "browser",
    "ストレージ": "storage",
    "アニメーション": "animation",
    "スクロール": "scroll",
    "オブジェクト": "object",
    "レイアウト": "layout",
    "プロパティ": "property",
    "継承": "inheritance",
    "クラス": "class",
    "メソッド": "method",
}


def identifiers(query: str) -> list[str]:
    return list(dict.fromkeys(IDENT.findall(unicodedata.normalize("NFKC", query))))[:12]


def profile(query: str) -> tuple[str, list[str], list[str]]:
    return _profile(query, os.getenv("KWR_TRANSLATE") != "0")


@lru_cache(maxsize=128)
def _profile(query: str, translate: bool) -> tuple[str, list[str], list[str]]:
    tokens = identifiers(query)
    products = {s.lower().split(".")[0] for s in tokens}
    key = next((k for k in PRODUCTS if k in products or (k == "ブラウザ" and k in query)), "")
    if not key and any(w in products for w in ("html", "js", "dom", "web", "webapi")):
        key = "mdn"
    if "rust" in products and key == "cargo" and re.search("初めて|最初|入門", query):
        return "rust", tokens, ["hello cargo"]
    if "np" in products:
        key = "numpy"
    if "docker-compose" in products:
        key = "docker"
    if "build.rs" in tokens or "cargo.toml" in query.lower():
        key = "cargo"
    specific = domain_terms(query) or concepts(key, query)
    # Prefer longer compounds, e.g. クエリパラメータ over a generic substring.
    matches = sorted((ja for ja in LEXICON if ja in query), key=len, reverse=True)
    inferred = specific or list(dict.fromkeys(LEXICON[ja] for ja in matches))[:5]
    if translate and (technical := terms(key, query)):
        inferred = list(dict.fromkeys(technical + inferred))[:6]
    return key, tokens, inferred


def expand(query: str) -> list[str]:
    _, words, translations = profile(query)
    # Preserve the order of concepts explicitly present in the input.
    positions = {en: query.index(ja) for ja, en in LEXICON.items() if ja in query}
    translations = sorted(translations, key=lambda term: positions.get(term, len(query)))
    variants = [query, " ".join(words)]
    if os.getenv("KWR_TRANSLATE") != "0" and translations and re.search("[ぁ-龥]", query):
        # Append qualifiers from non-overlapping compounds missing in primary intent.
        rest = query
        for ja in sorted((j for j in LEXICON if j in query), key=len, reverse=True):
            if ja in rest and len(translations) < 7:
                rest = rest.replace(ja, " ")
                if LEXICON[ja] not in translations:
                    translations.append(LEXICON[ja])
    if translations:
        variants.append(" ".join(dict.fromkeys(words + translations)))
    return list(dict.fromkeys(v for v in variants if v))


@lru_cache(maxsize=32768)
def parts(text: str) -> frozenset[str]:
    words = re.findall("[a-z0-9]+", text.lower())
    return frozenset(words) | {w[:-1] for w in words if len(w) > 3 and w.endswith("s")}


@lru_cache(maxsize=16)
def _postings(prefix: str, rows: tuple[tuple[str, str], ...]) -> dict[str, list[int]]:
    """Use the actual ordered rows as the generation key, including uncommitted edits."""
    result: dict[str, list[int]] = {}
    for i, (url, title) in enumerate(rows):
        path = unquote(url[len(prefix) :]).lower().rstrip("/").removesuffix(".html")
        keys = set(parts(path) | parts(title))
        keys.update(title[j : j + 2] for j in range(len(title) - 1) if not title[j].isascii())
        lower = title.lower()
        keys.update(lower[j : j + 4] for j in range(len(lower) - 3))
        for k in keys:
            result.setdefault(k, []).append(i)
    return result


def _subset(
    prefix: str, rows: tuple[tuple[str, str], ...], grams: set[str], features: list[tuple[str, frozenset[str], float]]
) -> list[tuple[str, str]]:
    # Every nonzero heading score has a matching token, Japanese bigram or title substring.
    index = _postings(prefix, rows)
    keys = grams.copy()
    for word, tokens, _ in features:
        keys.update(tokens)
        if len(word) >= 4:
            keys.add(word[:4])
    return [rows[i] for i in sorted({i for k in keys for i in index.get(k, [])})]


@lru_cache(maxsize=12)
def _titles(path: str, version: tuple[int, int, int], prefix: str, upper: str) -> tuple[tuple[str, str], ...]:
    from contextlib import closing

    with closing(Archive(path, read_only=True)) as db:
        return tuple(
            (u, t) for u, t in db.conn.execute("SELECT url,title FROM pages WHERE url>=? AND url<?", (prefix, upper))
        )


def headings(
    db: Archive, query: str, *, indexed: bool = False, snapshot: bool = False, prepared: bool = False
) -> list[SearchResult]:
    key, words, inferred = profile(query)
    if not key:
        return []
    prefix = "https://" + PRODUCTS[key]
    # All prefixes end in slash. The following ASCII character is 0.
    upper = prefix[:-1] + "0"
    terms = [s.lower() for s in words if s.lower() not in PRODUCTS]
    terms.extend(w.split(".")[-1] for w in list(terms) if "." in w)
    if key == "docker" and len(terms) > 0 and terms[0] == "compose" and inferred:
        terms = terms[1:]
    if key == "dockerfile":
        terms.append(key)
    # Prefer explicit symbols over general translated vocabulary.
    weights = {w: 10 / (i + 1) ** 0.5 for i, w in enumerate(terms)}
    specialized = key in ("rust", "cargo", "git", "docker", "react", "tokio") or bool(concepts(key, query))
    for i, w in enumerate(inferred):
        weights.setdefault(w, (16 if specialized else 6) / (i + 1) ** 0.5)
    features = [(w, parts(w), score) for w, score in weights.items() if parts(w)]
    grams = {s[i : i + 2] for s in re.findall(r"[ァ-ヶ一-龥ー]{2,}", query) for i in range(len(s) - 1)}
    candidates = []
    from .section_terms import generation

    filepath = db.path.resolve() if snapshot else None
    disk = None
    if prepared and indexed:
        from .title_index import lookup

        keys = grams.copy()
        for word, tokens, _ in features:
            keys.update(tokens)
            if len(word) >= 4:
                keys.add(word[:4])
        disk = lookup(db, prefix, keys)
    if disk is not None:
        subset = disk
    elif (
        filepath and indexed and not db.conn.in_transaction and not filepath.with_name(filepath.name + "-wal").exists()
    ):
        rows = _titles(str(filepath), generation(filepath), prefix, upper)
        subset = _subset(prefix, rows, grams, features)
    else:
        records = db.conn.execute("SELECT url,title FROM pages WHERE url>=? AND url<?", (prefix, upper))
        subset = _subset(prefix, tuple((u, t) for u, t in records), grams, features) if indexed else list(records)
    for url, title in subset:
        path = unquote(url[len(prefix) :]).lower().rstrip("/").removesuffix(".html")
        leaf = path.split("/")[-1]
        leaf_terms = parts(leaf)
        label = parts(title)
        path_terms = parts(path)
        score = sum(2.0 for g in grams if g in title)
        for word, p, w in features:
            if word.lower() == leaf or leaf in ("git-" + word, "cargo-" + word, "numpy." + word):
                score += 4 * w
            elif p <= leaf_terms:
                score += 2.6 * w
            elif p <= label:
                score += 1.8 * w
            elif p <= path_terms:
                score += w
            elif len(p) > 1 and p & leaf_terms:
                score += 0.6 * w
            elif len(word) >= 4 and word in title.lower():
                score += 0.6 * w
        if score:
            if key in ("javascript", "css") and ("/" + key + "/") in path:
                score *= 1.35
            if key in ("kubernetes", "k8s") and "/concepts/" in path:
                score *= 1.2
            if key == "docker" and "compose" in query.lower() and "compose" in path_terms:
                score *= 1.8
            if key == "rust" and path.startswith("book/"):
                score *= 1.5
            if key == "cargo" and path.startswith("reference/"):
                score *= 1.3
            if key == "nginx" and path.startswith("http/"):
                score *= 1.4
            if key == "numpy" and "/user/" in path:
                score *= 1.6
            if key == "python" and "/library/" in path:
                score *= 1.5
            if key == "fastapi" and "/tutorial/" in path:
                score *= 1.4
            if path.startswith("ja/"):
                score *= 1.1
            candidates.append((score, url, title))
    candidates.sort(key=lambda v: (-v[0], len(v[1]), v[1]))
    out: list[SearchResult] = []
    for score, url, title in candidates[:8]:
        row = db.conn.execute("SELECT substr(content,1,400) FROM pages WHERE url=?", (url,)).fetchone()
        if row is None:
            continue
        snippet = row[0]
        out.append(
            SearchResult(
                title=title,
                url=url,
                snippet=snippet,
                source="archive",
                rank=len(out) + 1,
                metadata={"heading_score": round(score, 3)},
            )
        )
    return out
