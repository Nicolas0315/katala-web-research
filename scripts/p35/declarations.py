"""Use document declarations to separate an API member from its owner or result."""

import re
import sqlite3
from contextlib import closing
from urllib.parse import urlsplit

from reference import NUMPY, WEB

TAGS = {
    "class": "クラス",
    "attribute": "属性",
    "method": "メソッド",
    "function": "関数",
    "event": "イベント",
    "struct": "構造体",
    "trait": "トレイト",
    "enum": "列挙型",
    "macro": "マクロ",
}


def numpy_declaration(header):
    # Only the signature field immediately after the heading has declaration status.
    line = header.partition("#")[2].lstrip()
    if m := re.match(r"(attribute|property|method|class|exception)\s", line):
        tag = m.group(1)
        return {"property": "attribute", "exception": "class"}.get(tag, tag)
    return "function" if re.match(r"[\w.]+\s*\(", line) else ""


def declaration(row, headers):
    u = row["url"]
    if u.startswith(NUMPY):
        return numpy_declaration(headers.get(u, ""))
    if u.startswith(WEB) and u[len(WEB) :].count("/") == 1:
        if u.endswith("_event"):
            return "event"
        title = row["title"].split("| MDN")[0]
        if "()" in title or "メソッド" in title:
            return "method"
        if "プロパティ" in title or "属性" in title:
            return "attribute"
    if urlsplit(u).hostname == "doc.rust-lang.org":
        kind = u.rsplit("/", 1)[-1].partition(".")[0]
        if kind == "fn":
            return "function"
        if kind in ("trait", "struct", "enum", "macro"):
            return kind
    return ""


def classify(archive, rows):
    with closing(sqlite3.connect(archive.resolve().as_uri() + "?mode=ro", uri=True)) as db:
        headers = dict(db.execute("SELECT url,substr(content,1,220) FROM pages WHERE url LIKE ?", (NUMPY + "%",)))
    return [declaration(row, headers) for row in rows]


def requested(query, host):
    if host == "doc.rust-lang.org":
        if re.search("トレイト(?:自体|の定義|を実装|を調べ|を探|で)|どのトレイト", query):
            return "trait"
        if "構造体" in query:
            return "struct"
        if re.search("返される型|返り値の型|戻り値の型|返す反復子の型|反復子の型を|具体的な型|結果を表す型", query):
            return "result"
        if re.search("列挙型(?:を|の)|列挙体", query):
            return "enum"
        if re.search("マクロ(?:で|を|の呼)", query):
            return "macro"
        if re.search("関数(?:を|の呼|の使い|で)|関数が知りたい|関数を呼", query):
            return "function"
    if host in {"numpy.org", "developer.mozilla.org"}:
        if re.search("(?:属性|プロパティ)(?:から|で|として|の値|経由|を読|を参照|を取得|を調べ)", query):
            return "attribute"
        if re.search("メソッド(?:で|から|を|として|の使い)", query):
            return "method"
        if host == "numpy.org":
            if re.search("クラス自体|型そのもの|型全体|クラス(?:自体)?の(?:仕様|概要)|インスタンスを作", query):
                return "class"
            if re.search("(?:単独の?|独立した|専用の?)関数|関数として|関数を呼", query):
                return "function"
        elif re.search("(?:イベント|通知)(?:を受け|を監視|が発生|を検知|で知り)", query):
            return "event"
    return ""


def match(request, tags):
    """An unspecified role or an unknown declaration carries no evidence."""
    if not request:
        return [0.0] * len(tags)
    accepted = {"struct", "enum"} if request == "result" else {request}
    return [1.0 if x in accepted else (-0.45 if x else 0.0) for x in tags]
