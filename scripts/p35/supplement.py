"""Optional longer purpose descriptions based on document scope and receiver type."""

import argparse
import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit

from evidence import compact
from indexing import context, lines

HOSTS = {"docker": "docs.docker.com", "linux": "docs.kernel.org", "numpy": "numpy.org", "rust": "doc.rust-lang.org"}


def clean(t):
    t = re.sub(r"(?m)^\s*(?::\w+:.*|\.\. (?:Author|contents|toctree|_|SPDX|image|figure).*|[-=~*]+)\s*$", " ", t)
    t = re.sub(r"(?m)^(?:author|authors?|contact|maintainer)\s*[:：].*", "", t, flags=re.I)
    t = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", t)
    t = re.sub(r"<[^>]*?@[^>]*?>|https?://\S+|\S+@\S+", " ", t)
    return " ".join(t.replace("**", "").replace(chr(96), "").split())


def guide(r, db):
    host = urlsplit(r["url"]).hostname
    raw = db.execute("SELECT substr(content,1,4000) FROM pages WHERE url=?", (r["url"],)).fetchone()[0]
    title = r["title"].split(" — ")[0]
    body = clean(raw)
    if host == "docs.kernel.org":
        body = body.partition("¶")[2] or body
        if body.lower().startswith(title.lower()):
            body = body[len(title) :]
        category = {
            "mm": "メモリ管理",
            "core-api": "カーネル内の実装",
            "networking": "ネットワーク",
            "admin-guide": "管理者向け設定",
            "trace": "トレース",
            "power": "電源管理",
            "scheduler": "タスクのスケジューリング",
            "filesystems": "ファイルシステム",
            "accounting": "プロセスの統計",
        }.get(r["path"].split("/")[0], "Linuxカーネル")
    elif host == "docs.docker.com":
        category = "Docker"
        if r["path"].startswith("reference/cli/"):
            body = (body.partition("short:")[2] or body).split("usage:")[0].split("pname:")[0].replace("long: |-", "")
            category = "Dockerの端末コマンド"
        elif "desktop/" in r["path"]:
            category = "Dockerデスクトップ"
        elif "compose-file/" in r["path"]:
            category = "複数サービスの構成ファイル"
        elif "engine/swarm/" in r["path"]:
            category = "コンテナのクラスタ管理"
        elif "build/" in r["path"]:
            category = "コンテナイメージのビルド"
        elif "docker-hub/" in r["path"]:
            category = "イメージの共有サービス"
    else:
        raise ValueError(host)
    return dict(url=r["url"], path=r["path"], title=category + " " + title, summary=body[:650])


def programming(row):
    host = urlsplit(row["url"]).hostname
    path = row["path"]
    title = row["title"].split(" — ")[0].replace(" - Rust", "")
    summary = row["summary"]
    desc = context(row)
    if host == "doc.rust-lang.org":
        role = {
            "cell": "内部可変性と借用",
            "borrow": "借用",
            "string": "所有する文字列",
            "str": "文字列スライス",
            "slice": "配列のスライス",
            "collections": "コレクション",
            "iter": "反復子",
            "ops": "演算子・範囲",
            "ptr": "生ポインタ",
            "fs": "ファイルシステム",
            "env": "環境変数・実行環境",
            "net": "ネットワーク",
            "fmt": "書式設定",
            "io": "入出力",
            "future": "非同期処理",
            "thread": "スレッド",
            "sync": "同期・スレッド間の共有",
            "alloc": "メモリ割り当て",
            "char": "文字",
            "process": "プロセス",
            "ffi": "他言語との連携",
            "os": "環境別の機能",
            "panic": "パニック",
            "any": "実行時の型情報",
            "vec": "可変長配列",
        }.get(path.split("/")[1] if "/" in path else "", "")
        if not path.startswith("std/"):
            role = ""
        if "cannot serve as an iterator" in summary.lower():
            desc = desc.replace("反復子", "")
        method = re.sub("^.*?ⓘ", "", row.get("method", ""))
        summary = compact(
            " ".join([summary.split("This struct is created by")[0][:260], method[:200], row.get("example", "")[:100]])
        )
        desc = role + " " + desc
    elif host == "numpy.org":
        owner = path.rsplit(".", 2)[0].split(".")[-1]
        if owner == "masked_array":
            desc = "マスク配列のメソッドまたは属性"
        elif owner in ("matrix", "ndarray", "recarray", "memmap", "chararray", "MaskedArray", "record", "dtype"):
            desc += " のメソッドまたは属性"
        elif owner == "numpy":
            desc += " 配列に対する関数・定数"
        summary = compact(" ".join([summary.split("Parameters")[0][:365], row.get("example", "")[:115]]))
    return dict(path=path, url=row["url"], title=compact(desc + " " + title), summary=summary)


def prepare(root, source, topic):
    archive = (root / "katala.db").resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(archive, uri=True)) as db:
        for row in lines(source):
            if urlsplit(row["url"]).hostname != HOSTS[topic]:
                continue
            if topic in ("linux", "docker"):
                yield guide(row, db)
            else:
                yield programming(row)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("source", type=Path)
    parser.add_argument("topic", choices=sorted(HOSTS))
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    with args.output.open("x", encoding="utf-8") as f:
        for row in prepare(args.root, args.source, args.topic):
            print(json.dumps(row, ensure_ascii=False), file=f)
