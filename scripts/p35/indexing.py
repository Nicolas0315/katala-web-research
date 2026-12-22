"""Build independent original, generated and context-rich views of the same local archive."""

import argparse
import hashlib
import json
import os
import re
from pathlib import Path
from urllib.parse import urlsplit

import numpy as np
from encoding import Encoder
from evidence import compact, passage

HOSTS = ("numpy.org", "doc.rust-lang.org", "docs.kernel.org", "docs.docker.com", "developer.mozilla.org")
VIEWS = {"source": 138, "goals": 96, "combined": 165}


def grounded(row, intents):
    """Use source identifiers to correct known terminology errors, never a query or gold URL."""
    host = urlsplit(row["url"]).hostname
    output = []
    op = row["url"].split(".")[-2]
    trig = re.fullmatch(r"(arc)?(sin|cos|tan)(h)?", op) if host == "numpy.org" else None
    source = (row.get("title", "") + " " + row.get("summary", "")).lower()
    for text in intents:
        # The model occasionally appends a translation or an English intent marker.
        text = re.sub(r"(?<=[ぁ-ん一-龥ァ-ヶ])(?:[ .]*)want(?:ed)?(?:$|[ :].*$)", "", text)
        if host == "docs.docker.com":
            terminology = (source + " " + row["url"]).lower()
            if "compose" in terminology:
                text = text.replace("コンポジット", "Compose")
            if "governance" in terminology:
                text = text.replace("治理", "ガバナンス")
        if host == "docs.docker.com" and re.search(r"\bimages?\b", source):
            text = text.replace("画像", "イメージ")
        if host == "doc.rust-lang.org":
            text = re.sub(r"\bimmutable\b", "変更不可", text, flags=re.I)
            text = re.sub(r"\bmutable\b", "変更可能", text, flags=re.I)
        if trig:
            base = {"sin": "正弦", "cos": "余弦", "tan": "正接"}[trig[2]]
            correct = ("逆" if trig[1] else "") + ("双曲線" if trig[3] else "") + base
            text = re.sub(r"(?:逆|双曲線|双曲|アーク)*(?:正弦|余弦|正接|サイン|コサイン|タンジェント)", correct, text)
        if text and text not in output:
            output.append(text)
    return output


def join(source, generated):
    by_url = {row["url"]: row["intents"] for row in generated}
    if len(generated) != len(by_url) or len({r["stamp"] for r in generated}) != 1:
        raise ValueError("Non-unique or mixed generation")
    if len(source) != len(by_url) or {r["url"] for r in source} != set(by_url):
        raise ValueError("Archive and generation must cover the same distinct pages")
    for row in source:
        if urlsplit(row["url"]).hostname in HOSTS:
            yield dict(row, intents=grounded(row, by_url[row["url"]]))


def context(row):
    path = row["path"]
    if path.startswith("doc/stable/reference/generated/numpy."):
        key = path.split("generated/numpy.", 1)[1].removesuffix(".html").lower().split(".")
        labels = {
            "matrix": "行列",
            "recarray": "レコード配列",
            "record": "レコードスカラー",
            "ndarray": "多次元配列",
            "memmap": "メモリマップ配列",
            "ma": "マスク付き",
            "maskedarray": "マスク配列",
            "chararray": "文字列配列",
            "strings": "文字列操作",
            "random": "乱数",
            "polynomial": "多項式",
            "linalg": "線形代数",
            "fft": "フーリエ変換",
            "hermite": "エルミート",
            "hermite_e": "確率論のエルミート",
            "hermitee": "確率論のエルミート",
            "legendre": "ルジャンドル",
            "laguerre": "ラゲール",
            "chebyshev": "チェビシェフ",
            "char": "文字列",
            "matlib": "行列",
            "dtype": "データ型",
        }
        pieces = list(dict.fromkeys(labels.get(k, k) for k in key[:-1]))
        if len(key) > 3 and key[0] == "polynomial":
            pieces.append("オブジェクト")
        return " ".join(pieces)
    if path.startswith("std/"):
        hints = [row.get("role", ""), row.get("creator", "")]
        if "/slice/" in path or "/str/" in path:
            hints.append("スライス" if "/slice/" in path else "文字列")
        if "iterator" in row["summary"].lower():
            hints.append("反復子")
        if re.search(r"mut[.]html$", path.lower()):
            hints.append("変更可能")
        if re.search(r"[.]R(?:Split|Chunks|Match)", path):
            hints.append("末尾から逆順")
        return compact(" ".join(hints))
    if path.startswith(("reference/cli/", "ja/docs/")):
        return ""
    return path.replace("-", " ").replace("_", " ").removesuffix(".html")


def enrich(rows, supplements):
    """Attach optional domain descriptions only after checking complete aligned shards."""
    by_host = {}
    for row in rows:
        by_host.setdefault(urlsplit(row["url"]).hostname, set()).add(row["url"])
    extra = {}
    for detail, generated in supplements:
        source = {row["url"]: row for row in detail}
        answers = {row["url"]: row for row in generated}
        hosts = {urlsplit(url).hostname for url in source}
        if (
            len(source) != len(detail)
            or len(answers) != len(generated)
            or set(source) != set(answers)
            or len(hosts) != 1
            or not hosts <= VIEW_PLANS.keys()
            or by_host.get(next(iter(hosts))) != set(source)
            or set(source) & extra.keys()
            or len({g["stamp"] for g in generated}) != 1
        ):
            raise ValueError("Supplement must cover one entire host exactly once")
        for url, doc in source.items():
            gloss = answers[url]["intents"]
            extra[url] = dict(title=doc["title"], summary=doc["summary"], goals=gloss[:1])
    for row in rows:
        value = extra.get(row["url"])
        if value is None:
            yield row
            continue
        goals = grounded(row, value["goals"])
        yield dict(
            row,
            extra=dict(value, goals=goals),
            original=row["intents"],
            intents=list(dict.fromkeys(goals + row["intents"])),
        )


def select_view(row, name):
    # Keep evidence orthogonal. An additional paraphrase may improve one channel
    # and drown out a distinctive source term in another.
    if "extra" not in row:
        return row
    host = urlsplit(row["url"]).hostname
    plan = VIEW_PLANS[host]
    mode = plan[("source", "goals", "combined").index(name)]
    if mode == "base":
        return dict(row, intents=row["original"])
    if mode == "merged":
        return row
    extra = row["extra"]
    return dict(row, title=extra["title"], summary=extra["summary"], intents=extra["goals"])


VIEW_PLANS = {
    "docs.kernel.org": ("base", "merged", "merged"),
    "docs.docker.com": ("detail", "base", "base"),
    "numpy.org": ("base", "merged", "base"),
    "doc.rust-lang.org": ("detail", "merged", "merged"),
}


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


def view(row, name):
    row = select_view(row, name)
    if name == "source":
        return passage(row)
    goals = "。".join(row["intents"])
    if name == "goals":
        return goals or passage(row)
    if name != "combined":
        raise ValueError("Unknown view")
    return compact(
        " ".join(
            (
                row["title"],
                context(row),
                goals,
                row["summary"][:220],
                row.get("method", "")[:150],
                row.get("example", "")[:85],
            )
        )
    )


def paired(row):
    if urlsplit(row["url"]).hostname == "developer.mozilla.org":
        row = dict(row, summary=web_description(row["summary"]))
    # Verify the proposed operation against source material, not the generated prose alone.
    return compact(
        " ".join(
            (row["title"], context(row), row["summary"][:260], row.get("method", "")[:155], row.get("example", "")[:75])
        )
    )


def lines(path):
    with path.open(encoding="utf-8") as f:
        return [json.loads(x) for x in f]


def checksum(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def build(args):
    rows = list(join(lines(args.source), lines(args.generated)))
    rows = list(enrich(rows, [(lines(a), lines(b)) for a, b in args.supplement]))
    root = args.output
    root.mkdir(parents=True, exist_ok=True)
    payload = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    dest = root / "rows.jsonl"
    if dest.exists() and dest.read_text() != payload:
        raise ValueError("Use a new directory for changed inputs")
    dest.write_text(payload)
    model = Encoder(args.encoder)
    for key, limit in VIEWS.items():
        target = root / (key + ".npy")
        if target.exists():
            raise FileExistsError(target)
        vectors = model.batches([view(r, key) for r in rows], limit=limit, batch=args.batch)
        np.save(target, vectors)
        print(key, vectors.shape, flush=True)
    manifest = {
        "version": 1,
        "encoder": args.encoder.name,
        "count": len(rows),
        "files": {f.name: checksum(f) for f in [dest, *[root / (k + ".npy") for k in VIEWS]]},
    }
    (root / "index.json").write_text(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    os.environ["TOKENIZERS_PARALLELISM"] = "false"
    p = argparse.ArgumentParser()
    for key in ("source", "generated", "encoder", "output"):
        p.add_argument(key, type=Path)
    p.add_argument("--batch", type=int, default=32)
    p.add_argument("--supplement", type=Path, action="append", nargs=2, metavar=("SOURCE", "GOALS"), default=[])
    build(p.parse_args())
