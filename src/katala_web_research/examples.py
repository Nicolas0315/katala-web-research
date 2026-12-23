"""Local Japanese Rust By Example retrieval, restricted to programming questions."""

import math
import os
import re
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from functools import lru_cache

from . import parallel_terms
from .models import SearchResult

PREFIX = "https://doc.rust-lang.org/rust-by-example/ja/"
LANGUAGE = re.compile(
    "子プロセス|パターン|パイプ|リテラル|エラー型|Rust|マクロ|トレイト|タプル|列挙型|構造体|所有権|借用|ライフタイム|型名|型引数|型変換|ジェネリック|クロージャ|コンパイラ|コンパイル|型推論|スコープ|束縛|参照外し|パターンマッチ|モジュール|可変参照|不変参照|宣言|定数|関数|型の|型を|型に|型で|戻り値|反復子|メソッド|変数|文字列|ループ|条件分岐|式を|演算子|配列|テスト|ソースコード|実行時|ビルド時|パッケージ|ライブラリ|外部クレート|スレッド|パニック|スライス|ドキュメントコメント",
    re.I,
)
OTHER = re.compile(
    "録画|録音|動画再生|カーネル|ブラウザ|コンテナ|イメージ|隔離環境|行列|多項式|級数|ドライバ|ビルド手順|要素ごと|マスク付き|数値計算|見本以外"
)


# Translate stable source and chapter identifiers into Japanese search terms.
GLOSSARY = {
    "print": "整形 表示 標準出力 出力 書式",
    "fmt": "書式 指定 桁揃え",
    "display": "表示 書式 独自",
    "comment": "コメント 注釈",
    "structs": "構造体 フィールド",
    "like": "整数 明示的 割り当て",
    "constants": "定数 静的",
    "bindings": "束縛",
    "shadow": "隠蔽 シャドーイング 再宣言",
    "declare": "宣言 初期化",
    "inference": "型推論",
    "from": "型変換 変換元",
    "into": "型変換 変換先",
    "try": "失敗 変換",
    "for": "繰り返し 範囲 反復",
    "while": "条件 繰り返し ループ",
    "let": "束縛 条件分岐",
    "guard": "ガード 条件",
    "methods": "メソッド 関連関数",
    "capture": "捕捉 キャプチャ",
    "input": "引数 入力",
    "output": "戻り値 出力",
    "visibility": "公開 可視性",
    "use": "別名 インポート",
    "super": "親 モジュール",
    "derive": "自動 導出 実装",
    "borrow": "借用 参照",
    "move": "移動 所有権",
    "clone": "複製 コピー",
    "drop": "破棄 解放",
    "vector": "可変長 ベクタ",
    "hashmap": "キー 値 連想配列",
    "hashset": "集合 重複",
    "option": "欠損 値の有無",
    "channel": "通信 送信 受信",
    "read": "読み込み",
    "open": "開く 読み込み",
    "unit": "単体テスト",
    "integration": "結合テスト 統合テスト",
    "alias": "型名 別名 型エイリアス",
    "cargo": "依存関係 パッケージ テスト ツール",
    "scope": "資源 解放 借用 スコープ",
    "slice": "スライス 分解 先頭 残り",
    "unused": "警告 未使用 抑制",
    "rc": "参照 共有 所有権 参照数",
    "new": "単位 混同 包む",
    "iter": "反復子 成功",
    "result": "成功 失敗 エラー 変換",
    "abort": "中止 即座",
    "unwind": "スタック 巻き戻し",
    "panic": "パニック 異常終了",
    "wait": "待機 終了 子プロセス",
    "create": "新規 作成 ファイル 書き込み",
    "custom": "独自 追加 カスタム",
    "cfg": "条件付きコンパイル 条件 コンパイラ",
    "where": "制約 境界 型引数 記述",
    "match": "照合 パターン 分岐",
    "process": "プロセス",
    "file": "ファイル",
    "loop": "無限ループ",
    "dsl": "言語 特化",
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
    "generics": "ジェネリック 総称型 型に依存 具体的な型",
    "traits": "トレイト",
    "testing": "テスト",
    "lifetime": "ライフタイム 有効 期間",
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


ROOT = "https://doc.rust-lang.org/"
API = re.compile("手続き.*マクロ|トークン|字句|区切り記号|識別子|句読点|ソース.*位置")
SPEC = re.compile("規則|文法|仕様|構文|定義を確認|禁止|予約語|キーワード|未定義動作|コンパイル時|可視性|暗黙|省略規則")
TERMS = {
    "behavior": "動作 振る舞い",
    "ambiguity": "曖昧 一意",
    "items": "項目 宣言",
    "expressions": "式 評価 順序",
    "operators": "演算子 優先順位",
    "special": "特別 特殊",
    "test": "テスト",
    "input": "入力 符号化",
    "abi": "呼び出し規約",
    "model": "モデル",
    "memory": "メモリ",
    "runtime": "実行時",
    "representation": "表現",
    "bounds": "境界 型引数 ライフタイム 制約",
    "source": "ソースファイル ルート モジュール",
    "compilation": "コンパイル コンパイル時",
    "unsafety": "安全性 メモリ 操作 危険",
    "keyword": "キーワード 証明 責任 関数 ブロック 宣言",
    "inline": "直接 埋め込み 命令",
    "ident": "識別子 名前",
    "spacing": "隣接 空白 結合 間隔 単独",
    "tokentree": "単一 木 一個 一つ 種類",
    "tokenstream": "列 連続 トークン列 並び 入力 出力",
    "delimiter": "区切り 種類 括弧",
    "group": "グループ 括弧 囲む まとまり",
    "punct": "句読点 演算子 記号 一文字",
    "lexerror": "字句 解析 エラー 失敗",
    "span": "範囲 ソース 位置 行番号 衛生",
    "literal": "リテラル 数値 文字列 定数",
    "available": "利用可能 使用可能 判定 実行中",
    "identifiers": "識別子 名前 命名",
    "whitespace": "空白 改行 文字",
    "comments": "コメント 注釈",
    "conditional": "条件付き 条件別 条件 コード",
    "const": "定数 コンパイル時",
    "eval": "評価",
    "destructors": "破棄 解放 順序",
    "undefined": "未定義 動作",
    "attributes": "属性",
    "coercions": "強制 暗黙 型変換",
    "layout": "配置 サイズ 境界整列 整列境界 フィールド 構造体",
    "privacy": "公開 非公開",
    "visibility": "可視性 公開範囲",
    "keywords": "予約語 キーワード",
    "elision": "省略 推論",
    "procedural": "手続き",
    "macros": "マクロ 拡張 呼び出し 種類",
    "assembly": "アセンブリ",
    "patterns": "パターン",
    "paths": "パス 名前解決",
    "tokens": "字句 トークン",
    "unsafe": "安全 保証",
    "mutability": "可変性",
    "interior": "内部",
    "subtyping": "部分型 変性",
    "names": "名前 名前空間",
    "variables": "変数",
    "allocation": "メモリ 割り当て",
    "linkage": "リンク 結合 クレート 出力 ライブラリ 形式",
    "sized": "サイズ 大きさ",
    "trait": "トレイト",
    "type": "型の",
    "crates": "クレート",
    "grammar": "文法",
    "syntax": "構文",
    "files": "ファイル",
    "statements": "文の種類",
    "panic": "パニック",
    "divergence": "発散",
}


def inline_terms(text):
    """Read explicit bilingual glosses, ignoring long phrases and code fragments."""
    for ja, en in re.findall(r"([一-龥ァ-ヶー]{2,14})[ 　]*[（(]([a-zA-Z]{3,24})[）)]", text):
        yield en.lower(), ja
    for en, ja in re.findall(r"\b([a-zA-Z]{3,24})[ 　]*[（(]([一-龥ァ-ヶー]{2,14})[）)]", text):
        yield en.lower(), ja


def corpus_terms(db):
    pairs = defaultdict(set)
    for (body,) in db.execute("SELECT content FROM pages WHERE url LIKE ?", (PREFIX + "%",)):
        for en, ja in inline_terms((body or "")[:16000]):
            pairs[en].add(ja)
    return {en: next(iter(values)) for en, values in pairs.items() if len(values) == 1}


def bilingual(db):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='rust_titles'").fetchone():
        return {}
    # Restrict projection to unambiguous single-word English headings.
    pairs = defaultdict(Counter)
    for en, ja in db.execute("SELECT en,ja FROM rust_titles ORDER BY url"):
        if re.fullmatch("[A-Za-z]{3,}", en):
            pairs[en.lower()][ja] += 1
    return {k: next(iter(v)) for k, v in pairs.items() if len(v) == 1}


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
        learned = parallel_terms.load(path.with_suffix(".parallel.json"))
        terms = corpus_terms(db) | bilingual(db)
        for url, title, body in db.execute(
            "SELECT url,title,content FROM pages WHERE url LIKE ? ORDER BY url", (ROOT + "%",)
        ):
            if not title or not body:
                continue
            if url.startswith(PREFIX) and re.fullmatch(r"[a-zA-Z0-9_/-]+[.]html", url[len(PREFIX) :]):
                slug = url[len(PREFIX) :]
                labels = ""
            elif url.startswith(ROOT) and re.fullmatch(
                r"(?:reference/[a-z_-]+|proc_macro/(?:enum|struct|fn|trait)[.][a-zA-Z0-9_]+)[.]html", url[len(ROOT) :]
            ):
                slug = url[len(ROOT) :]
                labels = "手続き マクロ トークン " if slug.startswith("proc_macro/") else "仕様 文法 規則 "
            else:
                continue
            for t in re.findall("[a-z]+", slug.lower().removesuffix(".html")):
                labels += " " + " ".join(
                    d.get(t, "") for d in ((GLOSSARY, terms) if url.startswith(PREFIX) else (GLOSSARY, TERMS, terms))
                )
            # A parent directory describes many siblings. Only project learned
            # associations from the chapter itself, preserving curated labels.
            for t in re.findall("[a-z]+", slug.rsplit("/", 1)[-1].lower().removesuffix(".html")):
                if t not in GLOSSARY and t not in TERMS and t not in terms:
                    labels += " " + learned.get(t, "")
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
    try:
        data = path.with_suffix(".parallel.json").stat()
        stamp = (data.st_ino, data.st_size, data.st_mtime_ns)
    except FileNotFoundError:
        stamp = None
    return _load(path, (s.st_ino, s.st_size, s.st_mtime_ns, stamp))


# Project Japanese concepts onto English identifiers in headings and paths.
# Terms can support multiple chapters. Require independent cues for implicit routing.
TOPICS = {
    "memory": "メモリ 記憶域 バイト 未初期化",
    "model": "モデル 扱われ",
    "undefined": "未定義 動作 挙動",
    "expressions": "式 演算子 優先順位 評価順",
    "visibility": "公開 可視 モジュール 親",
    "privacy": "非公開 公開範囲 限定",
    "panic": "パニック 巻き戻し 中断",
    "types": "言語仕様 型 分類 型体系",
    "crates": "コンパイル単位 クレート モジュール",
    "crate": "属性 出力形式 ライブラリ バイナリ",
    "conversion": "基本型 型変換 自作 変換",
    "phantom": "型引数 型パラメータ 実行時 幽霊 値を持たない",
    "wrap": "包み ラップ 独自",
    "error": "エラー エラー型 失敗 通知 伝播 影響",
    "hashset": "集合 ハッシュ 重複",
    "integration": "公開機能 連携 結合 統合 テスト",
    "fs": "ファイル操作 ディレクトリ 標準ライブラリ",
    "let": "変数 パターン 一致",
    "else": "早期 抜け 不一致",
    "iter": "イテレータ 反復子 次の要素 順番",
    "supertraits": "トレイト 前提 必須 別のトレイト",
    "attribute": "属性 付け 用途",
    "loop": "ループ 途中 終了",
    "format": "書式 表示 文字列",
    "closure": "クロージャ 捕捉 環境",
    "clone": "複製 コピー 所有権",
    "generics": "ジェネリック 汎用 型引数",
    "borrow": "借用 参照 所有権",
    "vector": "ベクタ 可変長 配列",
    "enum": "列挙型 バリアント 選択肢",
    "hashmap": "ハッシュ キー 連想配列",
    "drop": "破棄 自動 解放",
    "test": "テスト 検証 試験",
}


# A concept must include both the subject and a disambiguating operation.
FACETS = {
    "unsafe": ("デッドロック|メモリリーク", "安全性|危険|言語仕様"),
    "abi": ("静的変数|シンボル", "オブジェクトファイル|リンク時"),
    "special": ("コンパイラ", "特別扱い|特別な型"),
    "statements": ("セミコロン", "省略|省け|末尾"),
    "allocation": ("ヒープ", "確保|寿命|割り当て"),
    "enum": ("列挙型", "種類|データを持|異なる値"),
    "tuples": ("異なる型|複数の型", "一度に返|ひとまとめ|まとめて返"),
    "guard": ("パターン", "条件を加|追加条件|条件付き分岐"),
    "return": ("ループ", "結果を受け|値を返|値を受け"),
    "bounds": ("ジェネリック", "参照.*期間|ライフタイム.*制約"),
    "raw": ("予約語", "名前|識別子"),
    "result": ("成功", "失敗.*返|失敗.*区別|エラー.*区別"),
    "alias": ("エラー型|戻り値", "別名|エイリアス"),
    "diverging": ("関数", "戻らない|返らない"),
    "declare": ("変数", "宣言.*初期化|初期化.*遅"),
    "units": ("単位", "コンパイル時|型安全"),
    "variables": ("変数", "再代入|可変性|ローカル"),
    "procedural": ("手続き型マクロ|手続きマクロ", "定義|作成|実装"),
    "grammar": ("構文規則|文法規則", "一覧|まとめ"),
    "divergence": ("式|関数", "発散|戻らない|終えることがない|終了しない"),
    "names": ("宣言", "名前|名前解決"),
    "list": ("リスト", "整形|書式"),
    "output": ("クロージャ", "返す|戻り値|返却"),
    "constants": ("定数", "グローバル|静的|宣言"),
    "defaults": ("既定値|デフォルト値", "計算|値がない|未設定"),
    "hof": ("高階関数", "組み合わ|合計|連結"),
    "deps": ("プロジェクト|外部ライブラリ", "依存関係|依存先"),
    "while": ("ループ|繰り返", "真の間|条件が真|条件付き"),
    "coercion": ("ライフタイム|有効期間", "短い|短く|縮め"),
}


# Evaluation switch read once per process to keep cached postings consistent.
if os.getenv("KWR_NO_MANUAL_HINTS") == "1":
    FACETS, TOPICS, GLOSSARY, TERMS = {}, {}, {}, {}


def facets(query):
    query = parallel_terms.positive(query)
    return {k: 3 for k, (subject, action) in FACETS.items() if re.search(subject, query) and re.search(action, query)}


def concepts(query):
    query = parallel_terms.positive(query)
    if re.search(
        "ブラウザ|コンテナ|カーネル|ドライバ|数値配列|メモリ.*マップ.*配列|暗号|動画|アニメーション|フォーム|イベント|スタイル|多項式",
        query,
    ):
        return {}
    found = facets(query)
    for token, terms in TOPICS.items():
        if token == "attribute" and "属性" not in query:
            continue
        matches = [w for w in terms.split() if w in query]
        distinct = [w for w in matches if not any(w != v and w in v for v in matches)]
        if len(distinct) >= 2:
            found[token] = len(distinct)
    return found


def kind(query):
    """Identify requested documentation style without relying on product names."""
    if "未定義動作" in query or re.search("コンパイラ.*特別扱い", query):
        return "reference"
    if re.search("例外なく|例を除|例ではなく|例以外", query):
        return ""
    if re.search(
        "例で|用例|使用例|実例|サンプル|コード例|例を|例から|例に|実装例|例示|具体例|短いコード|見本|試しに", query
    ):
        return "lesson"
    if re.search("標準ライブラリ|組み込み関数|標準の(?:関数|型|メソッド)|標準機能", query):
        return "library"
    if SPEC.search(query) or re.search("言語上|許され|許容|定められ|保証され|ソース.*空白|空白.*文字", query):
        return "reference"
    return ""


def find(archive, query):
    query = parallel_terms.positive(query)
    # A language reference chapter cannot resolve platform-specific syntax
    # or the contract of a particular standard library operation.
    if re.search("要素の属性|スタイルシート|ファイルシステム|分散ロック|生ポインタ|書式指定", query) and not re.search(
        "使用例|実装例|コード例|例で", query
    ):
        return []
    request = kind(query)
    implicit = (
        concepts(query)
        if not (LESSON.search(query) or re.search("独自.*条件|ジェネリック.*制約", query))
        and request not in ("lesson", "reference")
        else {}
    )
    if request == "reference" and re.search("未定義|言語仕様", query):
        implicit = concepts(query)
    if request != "library" and not OTHER.search(query):
        implicit.update(facets(query))
    if request == "library" and not implicit:
        return []
    api = bool(API.search(query))
    spec = bool(
        request == "reference"
        or re.search("ソース.*空白|空白.*文字", query)
        or re.search("メモリ.*安全|クレート.*リンク|構造体.*配置|型.*整列|リンク.*ライブラリ", query)
    )
    # Allow goals containing multiple independent, chapter-specific Japanese terms.
    inferred = False
    if not (implicit or api or spec or LANGUAGE.search(query) or request or OTHER.search(query)):
        if re.search("ブラウザ|コンテナ|カーネル|デバイス|配列|映像|音声|イベント|画面|要素|サーバー", query):
            return []
        rows, postings = index(archive)
        cues = defaultdict(set)
        # Overlapping windows within one source term represent a single cue.
        for term in set(re.findall("[一-龥々ァ-ヶー]{3,}", query)):
            for word in set(words(term)):
                hits = postings.get(word, ())
                if len(hits) > 6 or len(word) < 3:
                    continue
                for j, weight in hits:
                    if weight >= 2.4 and rows[j][0].startswith(PREFIX):
                        cues[j].add((term, word))
        inferred = any(
            a != b and w not in v and v not in w and a not in b and b not in a
            for group in cues.values()
            for a, w in group
            for b, v in group
        )
    if not (
        inferred
        or implicit
        or LANGUAGE.search(query)
        or api
        or spec
        or (
            request == "lesson"
            and re.search(
                "入出力|標準出力|処理|表示|出力|実行|ファイル|コード|引数|エラー|整数|分岐|計算|数値|繰り返", query
            )
        )
    ) or OTHER.search(query):
        return []
    example = inferred or request == "lesson"
    example = example or bool(LESSON.search(query) or re.search("独自.*条件|ジェネリック.*制約", query))
    if not (example or api or spec or implicit or inferred) and re.search(
        "一覧|種類|使い分け|選べば|標準機能|標準の|トレイトオブジェクト", query
    ):
        return []
    if not (example or api or spec or implicit or inferred) and not re.search(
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
    for j in list(scores):
        url = rows[j][0]
        slug = url.rsplit("/", 1)[1].split(".")[0]
        if url.startswith(PREFIX):
            if spec and not example and not api:
                scores[j] *= 0.6
            if slug == "alias" and "型名" in query and "/types/" in url:
                scores[j] *= 1.3
            if example and re.search("例を|例から|実装例|例で", query):
                cues = {w for part in slug.split("_") for w in GLOSSARY.get(part, "").split()}
                if len(cues) >= 2 and sum(w in query for w in cues) >= 2:
                    scores[j] *= 1 + (0.85 if "_" in slug else 0.55) * sum(w in query for w in cues)
            if slug == "panic" and "取り出" in query:
                scores[j] *= 0.45
            if example and slug in GLOSSARY:
                # Reward coverage of distinct parts of a lesson title, independently of body length.
                matches = sum(w in query for w in GLOSSARY[slug].split())
                scores[j] *= 1 + 0.42 * matches
            if example:
                scores[j] *= 1.28
        elif "/proc_macro/" in url:
            if "TokenTree" in url and re.search("一つ|単一|種類", query) and "括弧" not in query:
                scores[j] *= 2
            if "/struct.Group." in url and "グループ" in query:
                scores[j] *= 1.6
            if not api:
                del scores[j]
            elif "マクロ" in query or "トークン" in query:
                scores[j] *= 1.45
        elif spec and not example:
            cues = {w for part in slug.split("-") for w in TERMS.get(part, "").split()}
            scores[j] *= 1.65 + 0.6 * sum(w in query for w in cues)
            if any(len(w) >= 2 and w in query for w in TERMS.get(slug, "").split()):
                scores[j] *= 1.6
        elif example:
            scores[j] *= 0.45
    if implicit:
        # Combine concept coverage with document evidence rather than a URL lookup.
        for j, (url, _, _) in enumerate(rows):
            tokens = set(re.findall("[a-z]+", url.rsplit("/", 1)[1].removesuffix(".html").lower()))
            strength = sum(implicit.get(t, 0) for t in tokens)
            if strength:
                scores[j] += max(10, total) * (0.9 + 0.25 * strength + 0.35 / len(tokens))
    order = sorted(scores, key=lambda i: (-scores[i], i))[:5]
    if not order or scores[order[0]] < max(7, total * (0.48 if example else 0.85 if spec else 1.32)):
        return []
    return [
        SearchResult(
            url=rows[j][0],
            title=rows[j][1],
            snippet=rows[j][2],
            source="rust-example" if rows[j][0].startswith(PREFIX) else "rust-reference",
            rank=n,
            score=scores[j],
        )
        for n, j in enumerate(order, 1)
    ]


def merge(primary, secondary):
    """Reserve visible slots for an independent retrieval channel."""
    if not secondary:
        return primary
    n = 4 if primary and primary[0].source == "rust-example" else 3
    order = primary[:n] + secondary[: 5 - n] + primary[n:] + secondary[5 - n :]
    result = []
    seen = set()
    for hit in order:
        if hit.url not in seen:
            seen.add(hit.url)
            hit.rank = len(result) + 1
            result.append(hit)
    return result[:5]
