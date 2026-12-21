"""Pairwise fine-tuning of the top two transformer layers and classification head."""

import json
import random
import sys
from pathlib import Path

import torch
from safetensors.torch import save_file
from transformers import AutoModelForSequenceClassification, AutoTokenizer

if __name__ == "__main__":
    model_dir, root, source = map(Path, sys.argv[1:4])
    torch.manual_seed(9)
    random.seed(9)
    tokenizer = AutoTokenizer.from_pretrained(model_dir, local_files_only=True)
    model = AutoModelForSequenceClassification.from_pretrained(
        model_dir, local_files_only=True, attn_implementation="eager"
    )
    model.requires_grad_(False)
    modern = model.config.model_type == "modernbert"
    if modern:
        model.model.layers[-2:].requires_grad_(True)
        model.head.requires_grad_(True)
    else:
        model.roberta.encoder.layer[-2:].requires_grad_(True)
    model.classifier.requires_grad_(True)
    model.to("mps").train()
    aligned = "--passages" in sys.argv
    if aligned:
        samples = [json.loads(line) for line in source.read_text().splitlines()]
        if not samples or any(len(pair) != 3 or not all(isinstance(t, str) for t in pair) for pair in samples):
            raise ValueError("Expected question, positive and negative passages")
    else:
        desc = {u.rstrip("/"): s for u, s, *_ in json.loads((root / "e5/purpose.json").read_text())}
        samples = []
        with source.open() as file:
            for line in file:
                x, hits = json.loads(line)
                gold = {u.split("#")[0].rstrip("/") for u in x["gold"]}
                good = [desc[u] for u in sorted(gold) if u in desc]
                bad = [desc[u] for h in hits if (u := h["url"].rstrip("/")) not in gold and u in desc]
                if good and bad:
                    samples.append((x["query"], good[0], bad[0]))
    random.shuffle(samples)
    params = [p for p in model.parameters() if p.requires_grad]
    opt = torch.optim.AdamW(params, lr=1e-5)
    losses = []
    for i in range(0, len(samples), 16):
        batch = [(q, s) for q, a, b in samples[i : i + 16] for s in (a, b)]
        inputs = tokenizer(
            batch, padding="max_length", max_length=64 if aligned else 96, truncation=True, return_tensors="pt"
        ).to("mps")
        opt.zero_grad()
        logits = model(**inputs).logits.reshape(-1, 2)
        loss = torch.nn.functional.softplus(logits[:, 1] - logits[:, 0]).mean()
        if not torch.isfinite(loss):
            raise ValueError("Nonfinite loss")
        loss.backward()
        torch.nn.utils.clip_grad_norm_(params, 1.0)
        opt.step()
        losses.append(float(loss.detach()))
        if i % 160 == 0:
            print(i, losses[-1], flush=True)
    print(len(samples), len(losses), sum(p.numel() for p in params), sum(losses) / len(losses))
    save_file(
        {n: p.detach().cpu().contiguous() for n, p in model.named_parameters() if p.requires_grad},
        root / (f"neural/{model_dir.name}.safetensors" if modern else "neural/tuned.safetensors"),
    )
