"""Local paragraph search with independent candidate budgets per documentation family."""

import os
import re
import sqlite3
from contextlib import closing
from functools import lru_cache

from . import examples, native_sections, parallel_terms
from .models import SearchResult

FAMILIES = ("lesson", "reference", "library")
SIGNAL = re.compile(
    "列挙型|所有権|借用|コンパイル|コンパイラ|トレイト|マクロ|ジェネリック|型引数|型推論|構造体|クロージャ|ライフタイム|スコープ|束縛|戻り値|関数|変数|型変換|型の|引数|タプル|イテレータ|反復子|スレッド|パターン|分岐|文字列|整数|配列|エラー|言語仕様|ソースコード|標準ライブラリ|メモリ|パニック|モジュール|クレート|コンストラクタ|ポインタ|ビルド|実行時|コンパイル時|言語上|文法|構文|リテラル|識別子|フィールド|属性|宣言|パスの解決|コンパイルエラー|定数|暗黙の|静的な|演算子|式の|型を|型に|型で|型と|型が|型へ|可変参照|プリミティブ|制御フロー|無名関数|型付け|代入式|数値型|列挙子|共用体|名前空間"
)


def terms(text):
    return set(examples.words(text)) | set(re.findall("[a-z]{3,}", text.lower()))


def initialize(db):
    db.execute("CREATE VIRTUAL TABLE lesson USING fts5(title UNINDEXED,url UNINDEXED,body UNINDEXED,heading,content)")
    db.execute(
        "CREATE VIRTUAL TABLE reference USING fts5(title UNINDEXED,url UNINDEXED,body UNINDEXED,heading,content)"
    )
    db.execute("CREATE VIRTUAL TABLE library USING fts5(title UNINDEXED,url UNINDEXED,body UNINDEXED,heading,content)")


def add(db, family, title, url, body, glossary):
    if family not in FAMILIES:
        raise ValueError(family)

    def expand(text):
        tokens = terms(text)
        for token in tuple(tokens):
            if token in glossary:
                tokens.update(examples.words(glossary[token]))
        return " ".join(sorted(tokens))

    slug = url.rsplit("/", 1)[-1].removesuffix(".html")
    insert = {
        "lesson": "INSERT INTO lesson VALUES(?,?,?,?,?)",
        "reference": "INSERT INTO reference VALUES(?,?,?,?,?)",
        "library": "INSERT INTO library VALUES(?,?,?,?,?)",
    }
    db.execute(insert[family], (title, url, body[:600], expand(title + " " + slug), expand(body)))


@lru_cache(maxsize=4)
def vocabulary(path, stamp):
    return parallel_terms.load(path)


def data_operation(query):
    return bool(
        re.search("レコード型|構造化配列|配列スカラー|マスク配列|欠損値|多次元配列", query)
        and not re.search("Rust|トレイト|借用|ライフタイム|コンパイラ", query, re.I)
    )


SYSTEM = re.compile(
    "ブロック入出力|ファイルシステム|カーネル|割り込み要求|デバイスドライバ|ページキャッシュ|ネットワーク名前空間|仮想ファイルシステム|割り込みハンドラ|ブロックデバイス"
)
MANUAL = re.compile(
    "説明文.{0,14}コード例.*(?:テスト|実行|抽出)|パッケージの依存関係|依存関係.*(?:バージョン|パッケージ|クレート)|依存パッケージ|依存先の版|ワークスペース|マニフェスト|パッケージ.*(?:公開|配布|登録|ビルド)|ビルドスクリプト|ビルドプロファイル|ロックファイル|エディション|言語の版を移行|字下げ|インデント|改行位置|整形規則|整形スタイル|未定義の動作|ポインタの有効性|アラインメント|自動生成.*文書|ライブラリの文書|参照数|弱い参照|所有権を放棄|組み込み機器向けにコンパイル|クロスコンパイル|マイコンの割り込み処理|コンパイル時|バイナリ生成|初期化前|未初期化|参照カウント|巻き戻|資源管理|有効期間|例外安全|組み込み開発|マイコン|マイクロコントローラ|ベアメタル|リンカ|リンク時|コンパイラ|コンパイル|コンパイル対象|警告を|警告の|ドキュメント生成|文書生成|クレート|ビルド対象|最適化レベル|ターゲット指定|未定義動作|安全でない|非安全|生ポインタ|メモリ配置|文書コメント"
)


def system_operation(query):
    query = parallel_terms.positive(query)
    return bool(
        SYSTEM.search(query) and not re.search("Rust|クレート|トレイト|借用|ライフタイム|マイコン", query, re.I)
    )


def route(archive, query):
    path = archive.with_name(archive.name + ".sections")
    result = native_sections.request(path, route=query) if path.is_file() else None
    if result in ("system", "data", "general"):
        return result
    if system_operation(query):
        return "system"
    return "data" if data_operation(parallel_terms.positive(query)) else "general"


def matches(query):
    query = parallel_terms.positive(query)
    return bool(
        not system_operation(query)
        and not data_operation(query)
        and (SIGNAL.search(query) or MANUAL.search(query))
        and not examples.OTHER.search(query)
    )


def eligible(archive, query):
    return matches(query) and archive.with_name(archive.name + ".sections").is_file()


def find(archive, query):
    if not eligible(archive, query):
        return []
    query = parallel_terms.positive(query)
    path = archive.with_name(archive.name + ".sections")
    lex = archive.with_name(archive.name + ".parallel.json")
    dictionary = vocabulary(lex, lex.stat().st_mtime_ns) if lex.is_file() else {}
    native = native_sections.request(path, query=query, keys=[], dictionary=dictionary)
    if native is not None:
        return [SearchResult(**row) for row in native]
    keys = terms(query)
    keys.update(k for k, v in dictionary.items() if any(w in query for w in v.split()))
    if not keys:
        return []
    match = " OR ".join('"' + k + '"' for k in sorted(keys, key=lambda t: (-len(t), t))[:48])
    groups = []
    with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        for family in FAMILIES:
            hits = {}
            sql = {
                "lesson": "SELECT title,url,body,-bm25(lesson,0,0,0,2,1) FROM lesson WHERE lesson MATCH ? ORDER BY 4 DESC,rowid",
                "reference": "SELECT title,url,body,-bm25(reference,0,0,0,2,1) FROM reference WHERE reference MATCH ? ORDER BY 4 DESC,rowid",
                "library": "SELECT title,url,body,-bm25(library,0,0,0,2,1) FROM library WHERE library MATCH ? ORDER BY 4 DESC,rowid",
            }[family]
            for title, url, body, score in db.execute(sql, (match,)):
                hits.setdefault(url, SearchResult(title, url, body, source="section-" + family, score=score))
                if len(hits) == 8:
                    break
            groups.append(list(hits.values()))
    # Scores from differently sized corpora are not comparable.
    return [group[i] for i in range(8) for group in groups if len(group) > i]


def combine(query, primary, extra):
    if not extra:
        return primary
    if data_operation(query) or system_operation(query):
        return primary
    style = examples.kind(query)
    if not style and re.search(
        "トレイト|ジェネリック|列挙型|クロージャ|借用|タプル|ライフタイム|イテレータ|構造体|コンパイル|マクロ", query
    ):
        style = "lesson"
    rust = any(h.url.startswith(examples.ROOT) for h in primary[:2])
    if not style and re.search("文法|構文|リテラル|言語仕様|共用体|型の定義|列挙子|キーワード|識別子", query):
        style = "reference"
    if (
        not rust
        and not MANUAL.search(query)
        and not examples.LANGUAGE.search(query)
        and not re.search("文法|言語仕様|構文|リテラル|共用体|列挙子", query)
    ):
        return primary
    if not style and MANUAL.search(query):
        style = "lesson"
    if not style and not rust:
        return primary
    if not style:
        style = "library" if "/std/" in primary[0].url else "lesson"
    if os.getenv("KWR_SECTION_BINARY"):
        # Keep large snippets and metadata in-process. Resolve only returned indices.
        candidates = primary + extra

        def compact(index, h):
            return dict(
                index=index,
                url=h.url,
                title=h.title,
                source=h.source,
                support=h.metadata.get("body_support"),
                pair=h.metadata.get("passage_rank"),
                semantic=h.metadata.get("semantic_position"),
            )

        native = native_sections.request(
            query=query,
            primary=[compact(i, h) for i, h in enumerate(primary)],
            extra=[compact(i, h) for i, h in enumerate(extra, len(primary))],
            style=style,
            rust=rust,
            indices=True,
        )
        if isinstance(native, list) and all(type(i) is int and 0 <= i < len(candidates) for i in native):
            result = [candidates[i] for i in native]
            for i, h in enumerate(result, 1):
                h.rank = i
            return result
    targeted = [h for h in extra if h.source == "section-" + style]
    # Protect the two leaders. Promote supporting evidence for a weak specialist tail.
    slots = 2 if not rust else 4
    result = []
    seen = set()
    for h in primary[:slots] + targeted[:2] + primary[slots:] + extra:
        if h.url not in seen:
            seen.add(h.url)
            h.rank = len(result) + 1
            result.append(h)
        if len(result) == 5:
            break
    return result


def rerank(archive, hits, semantic, query=""):
    """Fuse independent passage rankings, retrieving only local rows by URL."""
    if not semantic:
        return hits
    rows = {h.url: h for h in hits}
    path = archive.with_name(archive.name + ".sections")
    entries = [
        (url, entry)
        for url, entry in list(semantic.items())[:64]
        if url.startswith(examples.ROOT)
        and isinstance(entry, list)
        and len(entry) in (3, 4)
        and entry[1] in FAMILIES
        and isinstance(entry[2], int)
    ]
    native = native_sections.request(
        path, goal=query, lexical=[h.url for h in hits], resolve=[[url, e[1], e[2]] for url, e in entries]
    )
    support = []
    order = None
    if isinstance(native, dict):
        support = native.get("support", [])
        order = native["order"]
        native = native["rows"]
    scores = {} if order is not None else {h.url: 1 / (8 + i // 3) for i, h in enumerate(hits)}
    if native is None:
        native = []
        with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            statements = {
                "reference": "SELECT title,body FROM reference WHERE rowid=? AND url=?",
                "lesson": "SELECT title,body FROM lesson WHERE rowid=? AND url=?",
                "library": "SELECT title,body FROM library WHERE rowid=? AND url=?",
            }
            for i, (url, entry) in enumerate(entries):
                row = db.execute(statements[entry[1]], (entry[2], url)).fetchone()
                if row:
                    native.append((i, *row))
    for j, (i, title, body) in enumerate(native):
        url, entry = entries[i]
        rows[url] = SearchResult(title, url, body, source="section-" + entry[1], score=entry[0])
        if order is None:
            scores[url] = scores.get(url, 0) + 1.3 / (8 + i)
        if j < len(support) and support[j]:
            rows[url].metadata["body_support"] = support[j]
        rows[url].metadata["semantic_position"] = i + 1
        if len(entry) == 4 and isinstance(entry[3], int) and 1 <= entry[3] <= 8:
            rows[url].metadata["passage_rank"] = entry[3]
    if order is not None:
        return [rows[url] for url in order]
    return sorted(rows.values(), key=lambda h: scores[h.url], reverse=True)
