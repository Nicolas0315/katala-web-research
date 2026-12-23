"""Local Japanese Rust By Example retrieval, restricted to programming questions."""

import math
import re
import sqlite3
from collections import defaultdict
from contextlib import closing
from functools import lru_cache

from .models import SearchResult

PREFIX = "https://doc.rust-lang.org/rust-by-example/ja/"
LANGUAGE = re.compile(
    "パイプ|リテラル|エラー型|Rust|マクロ|トレイト|タプル|列挙型|構造体|所有権|借用|ライフタイム|型引数|型変換|ジェネリック|クロージャ|コンパイラ|コンパイル|型推論|スコープ|束縛|参照外し|パターンマッチ|モジュール|可変参照|不変参照|宣言|定数|関数|型の|型を|型に|型で|戻り値|反復子|メソッド|変数|文字列|ループ|条件分岐|式を|演算子|配列|テスト|ソースコード|実行時|ビルド時|パッケージ|ライブラリ|外部クレート|スレッド|パニック|スライス|ドキュメントコメント",
    re.I,
)
OTHER = re.compile(
    "カーネル|ブラウザ|コンテナ|イメージ|隔離環境|行列|多項式|級数|ドライバ|ビルド手順|要素ごと|マスク付き|数値計算|見本以外"
)


# Translate stable source and chapter identifiers into Japanese search terms.
GLOSSARY = {
    "if": "条件分岐",
    "else": "分岐",
    "boxing": "格納 ポインタ",
    "errors": "エラー型",
    "pointers": "ポインタ 参照外し",
    "destructure": "分解",
    "matching": "パターンマッチ",
    "arg": "コマンドライン 引数",
    "mut": "変更 変数",
    "pipe": "パイプ 子プロセス 標準入力 標準出力",
    "doc": "ドキュメント 生成",
    "conversion": "型変換",
    "string": "文字列 復元",
    "build": "ビルド時",
    "scripts": "スクリプト コード生成",
    "literals": "リテラル 数値",
    "debug": "デバッグ 整形",
    "unwrap": "取り出す パニック",
    "assoc": "関連",
    "items": "要素",
    "hello": "最小 プログラム",
    "bounds": "境界",
    "closure": "クロージャ",
    "return": "戻り値",
    "types": "型指定",
    "loops": "ループ",
    "functions": "関数",
    "macro": "マクロ",
    "generics": "ジェネリック",
    "traits": "トレイト",
    "testing": "テスト",
    "lifetime": "ライフタイム",
    "attribute": "属性",
    "cast": "型変換",
    "threads": "スレッド",
    "io": "入出力",
}
LESSON = re.compile(
    "条件分岐.*代入|エラー型.*(?:格納|ポインタ)|ポインタ.*(?:分解|参照外し)|変数.*変更.*宣言"
    "|パターンマッチ.*引数|子プロセス.*パイプ|ソースコード.*ドキュメント|型.*文字列.*復元"
    "|ビルド時.*スクリプト|リテラル.*型|構造体.*デバッグ|パニック.*取り出|トレイト.*関連.*要素"
    "|最小.*プログラム.*コンパイル|クロージャ.*捕捉|ジェネリック.*境界"
)


def words(text):
    for word in re.findall("[一-龥々ァ-ヶー]{2,}", text):
        for n in range(2, min(5, len(word)) + 1):
            for j in range(len(word) - n + 1):
                yield word[j : j + n]


@lru_cache(maxsize=2)
def _load(path, stamp):
    rows = []
    postings = defaultdict(list)
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        for url, title, body in db.execute(
            "SELECT url,title,content FROM pages WHERE url LIKE ? ORDER BY url", (PREFIX + "%",)
        ):
            if (
                not url.startswith(PREFIX)
                or not re.fullmatch(r"[a-zA-Z0-9_/-]+\.html", url[len(PREFIX) :])
                or not title
                or not body
            ):
                continue
            slug = url[len(PREFIX) :].removesuffix(".html")
            tokens = re.findall("[a-z]+", slug)
            labels = " ".join(GLOSSARY.get(t, "") for t in tokens)
            head = set(words(title + " " + labels))
            intro = set(words(body[:350]))
            for token in head | intro | set(words(body)):
                postings[token].append((len(rows), 2.4 if token in head else 1.35 if token in intro else 1.0))
            rows.append((url, title, body[:480]))
    return rows, dict(postings)


def index(archive):
    path = archive.with_name(archive.name + ".examples").resolve()
    if not path.is_file():
        return (), {}
    s = path.stat()
    try:
        wal = path.with_name(path.name + "-wal").stat()
        if wal.st_size:
            return _load.__wrapped__(path, None)
    except FileNotFoundError:
        pass
    return _load(path, (s.st_ino, s.st_size, s.st_mtime_ns))


def find(archive, query):
    if not LANGUAGE.search(query) or OTHER.search(query):
        return []
    example = bool(re.search("例で|用例|使用例|実例|サンプル|コード例|例を|例から|例に|実装例", query))
    example = example or bool(LESSON.search(query))
    if not example and re.search("一覧|種類|使い分け|選べば|標準機能|標準の|トレイトオブジェクト", query):
        return []
    if not example and not re.search(
        "トレイト|タプル|クロージャ|マクロ|構造体|列挙型|型推論|パターンマッチ|型引数|ライフタイム|束縛|ジェネリック|コンパイル|スコープ|クレート|所有権|借用",
        query,
    ):
        return []
    rows, postings = index(archive)
    scores = defaultdict(float)
    total = 0.0
    for k in sorted(set(words(query))):
        ids = postings.get(k)
        if not ids:
            continue
        w = math.log1p(len(rows) / len(ids)) * len(k)
        total += w
        for j, m in ids:
            scores[j] += m * w
    order = sorted(scores, key=lambda i: (-scores[i], i))[:5]
    if not order or scores[order[0]] < max(7, total * (0.48 if example else 1.32)):
        return []
    return [
        SearchResult(
            url=rows[j][0], title=rows[j][1], snippet=rows[j][2], source="rust-example", rank=n, score=scores[j]
        )
        for n, j in enumerate(order, 1)
    ]
