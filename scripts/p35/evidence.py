"""Build compact, source-only passages and resolve Rustdoc creation methods locally."""

import json
import re
import sqlite3
import sys
from collections import defaultdict
from contextlib import closing
from pathlib import Path
from urllib.parse import unquote, urlsplit

RUST = "https://doc.rust-lang.org/std/"
ITEM = re.compile(r"(?P<kind>struct|enum|trait|primitive|fn|macro|type)\.(?P<name>\w+)\.html$")
MARKER = re.compile(r"§(?:Examples?|Panics|Safety|Errors)|(?:Trait |Auto Trait )?Implementations§|Implementors§")
ROLES = {
    "trait": "トレイト",
    "struct": "構造体",
    "enum": "列挙型",
    "fn": "関数",
    "macro": "マクロ",
    "primitive": "基本型",
    "type": "型別名",
}


def compact(text):
    return " ".join(text.split())


def clean(text):
    text = re.sub(
        r"(?m)^\s*(?:\.\. (?:SPDX-.*|(?:toctree|contents|include|kernel-doc)::.*)|:[\w -]+:.*|[-=]{3,})$", " ", text
    )
    text = re.sub(r"\{\{(?:domxref|jsxref|cssxref|HTMLElement)\(['\"]([^'\"]+)['\"][^}]*\}\}", r"\1", text)
    text = re.sub(r"\{\{.*?\}\}|<!--.*?-->", " ", text, flags=re.S)
    text = re.sub(r"\[([^\]]*)\]\([^)]+\)", r"\1", text)
    text = compact(text.replace("**", "").replace(chr(96), ""))
    for prefix, end in [
        ("このページはコミュニティー", "Always switch to English"),
        ("助けを求める 言語", "¶"),
        ("このページに記載されている情報は古い", "英語版のページをご覧ください:"),
    ]:
        if text.startswith(prefix) and end in text:
            text = text.partition(end)[2].strip()
    return text


def creator(text, module=""):
    # Some rustdoc structs use local functions, others refer to receiver methods.
    if m := re.search(
        r"(?:[Cc]reated (?:by|with)|[Rr]eturned by|[Pp]roduced by) (?:the |calling )?(?:super::)?(\w+)::(\w+)", text
    ):
        return m[1], m[2]
    if m := re.search(
        r"(?:[Cc]reated (?:by|with)|[Pp]roduced by) (?:the |calling )?([a-z]\w*)(?: and \w+)?(?: methods?)? on (?:a |an )?(?:super::)?(\w+)",
        text,
    ):
        name = {"reader": "Read", "slices": "slice", "strings": "str", "bytes": "slice"}.get(m[2], m[2])
        return name, m[1]
    if module == "str" and (m := re.search(r"Created with the method (\w+)", text)):
        return "str", m[1]
    if m := re.search(r"[Cc]reated (?:by|with) (?:the |calling )?([a-z]\w*)(?:\(\)| function| or Iterator::)", text):
        return module, m[1]
    if module in ("mpsc", "mpmc") and (m := re.search(r"created by (\w*iter)\.", text)):
        return "Receiver", m[1]

    return None


def section(body, method, item="", argument=""):
    anchors = list(
        re.finditer(
            r"(?:Source(?:§)?(?:pub )?(?:unsafe )?(?:const )?|\bpub (?:const )?)fn " + re.escape(method) + r"\b", body
        )
    )
    if not anchors:
        return ""
    # Rustdoc lists borrowed and owned implementations under the same method.
    # Prefer the matching return type or explicit generic input, never a guessed overload.
    if len(anchors) > 1:
        matching = []
        for anchor in anchors:
            signature = body[anchor.end() : anchor.end() + 185].partition("ⓘ")[0].partition("Source")[0]
            if item and re.search(r"->.{0,65}\b" + re.escape(item) + r"\b", signature):
                matching.append(anchor)
            elif argument and re.search(r": " + re.escape(argument) + r"\b", signature):
                matching.append(anchor)
        if not matching:
            return ""
        anchors = matching
    start = anchors[0].start()
    fragment = body[start : start + 2200]
    fragment = re.split(r"(?:\d\.\d+\.\d+ )?· Source|Source§?(?:pub )?fn ", fragment[10:])[0]
    return compact(body[start : start + 10] + fragment)


def example(text):
    m = re.search(r"§Examples?\s+(.*?)(?:§|· Source|Trait Implementations|$)", text, flags=re.S)
    return compact(m[1])[:220] if m else ""


def rust_evidence(url, body, owners):
    match = ITEM.search(url)
    role = ROLES[match["kind"]] if match else "標準ライブラリ"
    body = body.partition("Expand description")[2] or body
    intro = MARKER.split(body, 1)[0]
    out = {"role": role, "summary": compact(intro)[:550], "example": example(body[:3200])}
    base = url.rsplit("/", 1)[0]
    module = base.rsplit("/", 1)[-1]
    owner = creator(intro[:1400], module) if match and match["kind"] in ("struct", "enum", "type") else None
    if owner and owner[0] != match["name"]:
        name, method = owner
        out["creator"] = name + "::" + method
        if name == module and name not in ("str", "slice"):
            fname = base + "/fn." + method + ".html"
            if fname in owners:
                doc = owners[fname][0][1].partition("Expand description")[2]
                if doc:
                    out["parent"] = fname
                    out["method"] = compact(MARKER.split(doc, 1)[0])[:440]
                    out["example"] = out["example"] or example(doc[:3200])
                    return out
        options = sorted(
            owners.get(name, []), key=lambda pair: (pair[0].rsplit("/", 1)[0] != url.rsplit("/", 1)[0], pair[0])
        )
        for link, doc in options:
            generic = re.search(re.escape(out["creator"]) + r"<(\w+)>", intro)
            if info := section(doc, method, match["name"], generic[1] if generic else ""):
                out["parent"] = link
                out["method"] = compact(MARKER.split(info, 1)[0])[:440]
                out["example"] = out["example"] or example(info)
                break
    return out


def build(rows):
    owners = defaultdict(list)
    for url, title, body in rows:
        if url.startswith(RUST) and "/fn." in url:
            owners[url].append((url, body))
        if url.startswith(RUST) and (m := ITEM.search(url)) and m["kind"] in ("struct", "enum", "trait", "primitive"):
            owners[m["name"]].append((url, body))
    for url, title, body in rows:
        data = {"url": url, "title": compact(title)[:140]}
        if url.startswith(RUST):
            data.update(rust_evidence(url, body, owners))
        else:
            body = body[:5000]
            if url.startswith("https://numpy.org/"):
                split = body.split("# ", 2)
                body = split[-1] if len(split) == 3 else body
                if "Examples" in body:
                    data["example"] = compact(body.partition("Examples")[2])[:170]
            if url.startswith("https://developer.mozilla.org/"):
                body = body.split("Always switch to English", 1)[-1]
                body = body.partition("## ブラウザーの互換性")[0]
            if url.startswith("https://docs.kernel.org/"):
                body = re.sub(
                    r"^English (?:Chinese \(Simplified\) Chinese \(Traditional\)|Portuguese \(Brazilian\)) ", "", body
                )
            data["summary"] = clean(body)[:500]
        data["path"] = unquote(urlsplit(url).path).strip("/")[-135:]
        yield data


def passage(row):
    """Keep the page's own name and summary before evidence from the owner."""
    return compact(
        " ".join(
            [
                row["title"],
                row.get("role", ""),
                row["summary"][:300],
                row.get("creator", ""),
                row.get("method", "")[:210],
                row.get("example", "")[:110],
            ]
        )
    )


def read(root):
    with closing(sqlite3.connect((root / "katala.db").resolve().as_uri() + "?mode=ro", uri=True)) as db:
        rows = db.execute(
            "SELECT url,title,CASE WHEN url LIKE 'https://doc.rust-lang.org/std/%' THEN content ELSE substr(content,1,5000) END FROM pages ORDER BY url"
        ).fetchall()
    return list(build(rows))


if __name__ == "__main__":
    records = read(Path(sys.argv[1]))
    with Path(sys.argv[2]).open("w") as out:
        for record in records:
            print(json.dumps(record, ensure_ascii=False), file=out)
    print(
        len(records),
        {
            k: sum(bool(x.get(k)) for x in records if x["url"].startswith(RUST))
            for k in ("creator", "parent", "example")
        },
    )


def web_description(text):
    # Skip MDN's browser-availability banner when selecting a short pair excerpt.
    head, mark, tail = text.partition("完全な互換性情報を見る もっと詳しく")
    if (
        mark
        and len(head) <= 250
        and tail.strip()
        and ("Baseline" in head or "ベースライン" in head or "利用可能性" in head)
    ):
        return tail.strip()
    return text
