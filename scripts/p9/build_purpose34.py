"""Encode Japanese operation summaries and concise source evidence offline."""

import json
import re
import sqlite3
import sys
from pathlib import Path

import numpy as np
from build_tasks import ACTIONS, WORDS, terms
from embed import encode
from transformers import AutoModel, AutoTokenizer

ACTIONS34 = {
    "returns": "取得",
    "determines": "判定",
    "retrieves": "取得",
    "sets": "設定",
    "allows": "指定",
    "represents": "表現",
    "provides": "利用",
    "contains": "保持",
    "converts": "変換",
    "indicates": "確認",
    "constructs": "生成",
    "register": "登録",
    "resize": "サイズ変更",
    "clear": "消去",
    "list": "一覧表示",
    "initialize": "初期化",
    "extract": "抽出",
    "iterate": "反復",
    "measure": "測定",
    "attach": "接続",
    "detach": "切断",
}


def purpose(title, body):
    body = body.split("Expand description")[-1].split("§Examples")[0]
    body = re.sub(r"\[[^]]*\]\([^)]+\)|\.\. SPDX-License-Identifier:.*|\{\{.*?\}\}|[-=]{3,}", " ", body)
    body = " ".join(body.split())
    if body.startswith("このページはコミュニティー"):
        body = body.split("Always switch to English", 1)[-1]
        body = re.sub(r"^このページはコミュニティー.*?翻訳されました。", "", body)
    if body.startswith("助けを求める 言語"):
        body = body.partition("¶")[2] or title
    if body.startswith("このページに記載されている情報は古い"):
        body = body.partition("英語版のページをご覧ください:")[2] or title
    if title == "Redirection":
        title = body.removeprefix("Redirecting to ").split(".html")[0]
    body = body.replace("**", "").replace("`", "").strip()[:360]
    if re.search("[ぁ-ん]{2}", body):
        sentence = re.split("[。！？]", body)[0][:110]
        goal = re.sub("します$|できます$|することができます$", "したい", sentence)
        if not goal.endswith("したい"):
            goal = re.sub(r"(?:です|ます|である)$", "", sentence) + "について確認したい"
    else:
        tokens = terms(title + " " + body)
        action = next((WORDS[w] for w in tokens if w in ACTIONS), None)
        verb = action or next((ACTIONS34[w] for w in re.findall("[a-z]+", body.lower()) if w in ACTIONS34), "利用")
        nouns = list(dict.fromkeys(WORDS[w] for w in tokens if w in WORDS and w not in ACTIONS and WORDS[w] != verb))
        goal = ("・".join(nouns[:6]) or title[:45]) + "を" + verb + "したい"
    return goal, body[:230]


def main(root, model):
    urls = sorted(u for u, *_ in json.loads((root / "e5/purpose.json").read_text()))
    rows = []
    with sqlite3.connect((root / "katala.db").resolve().as_uri() + "?mode=ro", uri=True) as db:
        for u in urls:
            title, body = db.execute("select title,substr(content,1,3000) from pages where url=?", (u,)).fetchone()
            goal, evidence = purpose(title, body)
            rows.append([u, goal, title[:65], evidence])
    (root / "neural/purpose34.json").write_text(json.dumps(rows, ensure_ascii=False))
    texts = ["passage: " + g + " " + d + " " + t for _, g, t, d in rows]
    t = AutoTokenizer.from_pretrained(model, local_files_only=True)
    m = AutoModel.from_pretrained(model, local_files_only=True, attn_implementation="eager").eval().half().to("mps")
    chunks = []
    for i in range(0, len(rows), 64):
        chunks.append(encode(m, t, texts[i : i + 64]))
        if i % 1024 == 0:
            print(i, flush=True)
    vectors = np.vstack(chunks)
    if not np.isfinite(vectors).all():
        raise ValueError("Invalid purpose vectors")
    np.savez(root / "neural/purpose34.npz", urls=urls, vectors=vectors)


if __name__ == "__main__":
    main(*map(Path, sys.argv[1:]))
