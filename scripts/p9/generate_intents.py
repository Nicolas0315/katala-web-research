"""Generate Japanese search intents locally from official page descriptions only."""

import json
import random
import re
import sys
from collections import defaultdict
from pathlib import Path
from urllib.parse import urlsplit


def selection(rows, limit):
    groups = defaultdict(list)
    for url, desc, *_ in sorted(rows):
        if len(desc) >= 24:
            groups[urlsplit(url).netloc].append((url, desc))
    rng = random.Random(716)
    for group in groups.values():
        rng.shuffle(group)
    while limit and any(groups.values()):
        for group in groups.values():
            if group and limit:
                yield group.pop()
                limit -= 1


def clean(s):
    s = s.strip(" 「」\n。")
    if not 10 <= len(s) <= 65 or not s.endswith("たい") or not re.search("[一-龥]", s):
        return ""
    if re.search(r"[{}<>\n。！？?]|質問|資料|回答|翻訳|したい.*したい|https|[a-zA-Z_]{4,}", s):
        return ""
    return s


if __name__ == "__main__":
    from mlx_lm import batch_generate, load

    root = Path(sys.argv[2])
    model, tok = load(sys.argv[1])
    rows = list(selection(json.loads((root / "e5/purpose.json").read_text()), int(sys.argv[3])))
    with (root / "neural/llm-intents.jsonl").open("x") as f:
        for i in range(0, len(rows), 48):
            batch = rows[i : i + 48]
            prompts = [
                tok.apply_chat_template(
                    [
                        {
                            "role": "user",
                            "content": "技術文書の用途を自然な日本語で短く一文にしてください。関数名やコマンドを省き、具体的な対象と操作を「〜したい」で表す。説明不要。例：複数の配列を横方向につなげたい。\n文書："
                            + s[:215],
                        }
                    ],
                    tokenize=True,
                    add_generation_prompt=True,
                )
                for u, s in batch
            ]
            for (u, s), answer in zip(batch, batch_generate(model, tok, prompts, max_tokens=36).texts, strict=True):
                print(json.dumps([u, clean(answer), answer], ensure_ascii=False), file=f)
            f.flush()
