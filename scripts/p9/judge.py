"""Blind label check using a separate local model and shuffled same-topic documents."""

import json
import random
import re
import sys
from pathlib import Path


def compare(model_dir, questions, index):
    from mlx_lm import batch_generate, load

    model, tokenizer = load(str(model_dir))
    docs = {u: d for u, d, *_ in json.loads(index.read_text())}
    rng = random.Random(132)
    jobs = []
    for q in questions:
        url = q["gold"][0]

        def grams(text):
            return set(re.findall(r"[a-z]{3,}|[一-龥ァ-ヶ]{2}", text.lower()))

        def signature(u):
            return grams(u.split("/")[-1] + " " + docs[u][:130])

        target = signature(url)
        alternatives = [row["gold"][0] for row in questions if row["topic"] == q["topic"] and row["id"] != q["id"]]
        rng.shuffle(alternatives)
        alternatives.sort(key=lambda u: -len(target & signature(u)) / max(1, len(target | signature(u))))
        choices = [url, *alternatives[:2]]
        if len(choices) != 3:
            raise ValueError("Need three documents in each topic")
        rng.shuffle(choices)
        for group in (choices, choices[1:] + choices[:1]):
            prompt = (
                "次の日本語の目的を直接達成できる公式資料を選んでください。回答は A、B、C の一文字のみ。該当なしなら D。目的："
                + q["query"]
                + "\n"
            )
            prompt += "\n".join(
                f"{letter}. {u.rstrip('/').split('/')[-1]} {docs[u][:170]}"
                for letter, u in zip("ABC", group, strict=True)
            )
            jobs.append(
                (
                    q["id"],
                    group,
                    tokenizer.apply_chat_template(
                        [{"role": "user", "content": prompt}], tokenize=True, add_generation_prompt=True
                    ),
                )
            )
    for i in range(0, len(jobs), 16):
        batch = jobs[i : i + 16]
        answers = batch_generate(model, tokenizer, [p for _, _, p in batch], max_tokens=6).texts
        for (key, group, _), answer in zip(batch, answers, strict=True):
            letter = answer.strip().upper()[:1]
            yield dict(id=key, choices=group, choice=group["ABC".index(letter)] if letter in ("A", "B", "C") else None)


if __name__ == "__main__":
    model, labels, index = map(Path, sys.argv[1:])
    for result in compare(model, json.loads(labels.read_text()), index):
        print(json.dumps(result, ensure_ascii=False), flush=True)
