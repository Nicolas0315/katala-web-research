"""Generate extractive QA pairs locally from previously archived public descriptions."""

import json
import random
import re
import sys
from pathlib import Path

from mlx_lm import batch_generate, load


def eligible(u):
    return bool(
        re.search(
            r"git-scm.com/docs/git-|/reference/cli/docker/|/cargo/commands/|/cargo/reference/|/book/ch|ja.react.dev/(learn|reference)/|fastapi.tiangolo.com/(tutorial|advanced)/|/concepts/|nginx.org/en/docs/http/|/generated/numpy\.[a-z0-9_]+\.html|/library/|/Global_Objects/|Web/API/(Element|Document|Window|Node|Event)/|/admin-guide/",
            u,
        )
    )


if __name__ == "__main__":
    directory, root = map(Path, sys.argv[1:3])
    model, tokenizer = load(str(directory))
    rows = [(u, s) for u, s, *_ in json.loads((root / "e5/purpose.json").read_text()) if eligible(u) and len(s) >= 16]
    random.Random(91).shuffle(rows)
    path = root / "neural/generated.jsonl"
    seen = {json.loads(line)[0] for line in path.read_text().splitlines()} if path.exists() else set()
    rows = [r for r in rows[: int(sys.argv[3])] if r[0] not in seen]
    with path.open("a", encoding="utf-8") as out:
        for i in range(0, len(rows), 32):
            batch = rows[i : i + 32]
            prompts = [
                tokenizer.apply_chat_template(
                    [
                        {
                            "role": "user",
                            "content": "次の技術資料を探す人の質問を日本語で一つだけ作成。API名やコマンド名を書かず、操作目的を「〜したい」の形で短く一文だけ出力。例：配列を逆順に並べたい。資料："
                            + s[:200],
                        }
                    ],
                    tokenize=True,
                    add_generation_prompt=True,
                )
                for _, s in batch
            ]
            result = batch_generate(model, tokenizer, prompts, max_tokens=40)
            for (u, desc), text in zip(batch, result.texts, strict=True):
                q = text.strip().split("\n")[0].strip("「」 ")
                print(json.dumps([u, q, desc], ensure_ascii=False), file=out)
            out.flush()
            print(i + len(batch), flush=True)
