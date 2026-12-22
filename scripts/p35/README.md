# Local Japanese intent ranking

This optional Apple Silicon experiment serves Japanese purpose queries for NumPy, Rust, Linux, Docker and MDN. Leave `KWR_FUSED` unchanged to preserve the existing search behaviour. Direct identifiers, protected operations, other products and explicitly enabled external search follow the existing pipeline. A failed model request emits a warning and falls back to that pipeline.

Use a separate Python 3.12 environment with MLX 0.33.0, mlx-lm 0.29.1, Transformers 4.57.6, NumPy 2.5.5, SciPy 1.18.1 and LightGBM 4.7.0. Keep it separate from the legacy PyTorch worker and its OpenMP runtime. The MCP package has no new runtime dependencies. All model paths below must refer to trusted, local model directories.

The tested generator was mlx-community/Qwen3-4B-Instruct-2507-4bit. The embedding model was mlx-community/Qwen3-Embedding-0.6B-8bit. The final pair scorer uses the unquantized Qwen/Qwen3-Reranker-0.6B. For the first round of multilingual screening, set `SCREEN` to a local cross-encoder/mmarco-mMiniLMv2-L12-H384-v1 checkpoint with its tokenizer and safetensors weights. Archive, generated text, evaluation inputs, indexes, logs and weights belong outside this repository.

## Build from an existing official archive

Use a new private directory for `DATA`, and set `ARCHIVE_ROOT` to the directory containing `katala.db`. Set `GENERATOR`, `ENCODER` and `CROSS` to the local model directories. Run from the repository root. Use a new output directory when the sources or weights change.

```sh
set -eu
umask 077
export TOKENIZERS_PARALLELISM=false USE_TORCH=0
mkdir -p "$DATA"
python scripts/p35/evidence.py "$ARCHIVE_ROOT" "$DATA/source.jsonl"
while true; do
    python scripts/p35/generate.py "$GENERATOR" "$DATA/source.jsonl" "$DATA/goals.jsonl" --tokens 76 --batch 48 --limit 384
    test "$(wc -l < "$DATA/goals.jsonl")" -eq "$(wc -l < "$DATA/source.jsonl")" && break
done
for topic in linux docker rust numpy; do
    case "$topic" in
        linux|docker) style=guide ;;
        rust|numpy) style=code ;;
    esac
    source_file="$DATA/$topic-source.jsonl"
    goals_file="$DATA/$topic-goals.jsonl"
    if test ! -f "$source_file"; then
        python scripts/p35/supplement.py "$ARCHIVE_ROOT" "$DATA/source.jsonl" "$topic" "$source_file"
    fi
    while true; do
        python scripts/p35/generate.py "$GENERATOR" "$source_file" "$goals_file" --style "$style" --tokens 58
        test "$(wc -l < "$goals_file")" -eq "$(wc -l < "$source_file")" && break
    done
done
python scripts/p35/indexing.py "$DATA/source.jsonl" "$DATA/goals.jsonl" "$ENCODER" "$DATA/intent35" \
    --supplement "$DATA/linux-source.jsonl" "$DATA/linux-goals.jsonl" \
    --supplement "$DATA/docker-source.jsonl" "$DATA/docker-goals.jsonl" \
    --supplement "$DATA/rust-source.jsonl" "$DATA/rust-goals.jsonl" \
    --supplement "$DATA/numpy-source.jsonl" "$DATA/numpy-goals.jsonl"
```

## Build focused descriptions (optional)

The additional generator is mlx-community/Qwen3-14B-4bit. Set `FOCUSED` to its local path. To skip this step, go directly to training. Each chosen product needs the complete supplement source file from the previous step. The generator produces a user goal and a short technical description. The index stores their vectors separately from the retrieval channels. At inference, relative similarity to these vectors can change the order within the best eight. The generator does not run at query time.

For Linux and Rust the additional vector is the mean of the embeddings for the goal alone and the goal with its technical description. Docker uses the title and the opening source text alongside the localized text. Center scores within a single request. A missing vector contributes zero. For Rust, apply half the relative score before screening and the full score when comparing the last two candidates. This reduces the impact of ambiguous descriptions when selecting similar types.

```sh
for topic in linux docker rust; do
    source_file="$DATA/$topic-source.jsonl"
    goals_file="$DATA/$topic-focused.jsonl"
    while true; do
        python scripts/p35/generate.py "$FOCUSED" "$source_file" "$goals_file" --style focused --tokens 96 --batch 16 --limit 160
        test "$(wc -l < "$goals_file")" -eq "$(wc -l < "$source_file")" && break
    done
done
python scripts/p35/purpose_vectors.py "$DATA/intent35" "$ENCODER" \
    --product "$DATA/linux-source.jsonl" "$DATA/linux-focused.jsonl" \
    --product "$DATA/docker-source.jsonl" "$DATA/docker-focused.jsonl" \
    --product "$DATA/rust-source.jsonl" "$DATA/rust-focused.jsonl"
```

## Train on previously released questions

```sh
python scripts/p35/train.py "$DATA/intent35" "$ENCODER" "$CROSS" "$DATA/train.json" --k 2 --screen "$SCREEN"
```

The generator checks its input and script on resume. Base and supplemental generation process up to 384 pages per process in batches of at most 48. Focused generation caps these at 160 and 16 respectively. Use smaller batches on hosts with less unified memory. Keep model files unchanged across restarts.

Each supplement is optional and must cover the full product. The guide prompt separates headings and CLI summaries. The code prompt spells out types and the relationship to the creating function. Each dense view selects the base text, both descriptions, or detailed evidence according to the product. The sparse index also sees the additional Japanese text. The MDN excerpt for the cross-encoder skips the standard compatibility banner. Original pages and user-facing excerpts remain in the archive.

Use past labeled intent examples in the format accepted by `scripts/p9/blind_eval.py` for training. Each record needs a topic, a query, kind `intent`, and a list of accepted official URLs under `gold`. Keep new evaluation inputs and all their labels separate. Missing positives are recorded as losses in coverage and never injected into candidates. Historical questions are grouped by primary URL for out-of-fold selection. The rankers learn separately from retrieval disagreements, the 64-page shortlist and the final paired comparisons.

Each question has three separate embedding searches and two lexical searches. Merge their unique pages, then keep 64 and 16 with two separate models. Preserve the strongest matches in each dense channel at the first cut. Within the top eight, score explicit object, direction, ownership and interface cues as soft preferences. Train an additional regularized pairwise projection on the final token features from the cross-encoder. Use the original source and structural context for this stage. With the command above, a multilingual MiniLM cross-encoder scores the first six pairs for each request. It receives the localized purposes and the document heading. The last eight transformer layers and classifier are fine-tuned on groups of one positive and four retrieved negatives for two epochs with a 128-token input budget. Inference uses 96 tokens per pair. The Qwen model then checks two pairs against the original text with a 140-token budget.

The MiniLM implementation accepts the specified XLM-R layout and runs with MLX. The training output contains fitted screening weights and checksums for the base model and tokenizer. At startup the worker prepares the document token IDs and compiles fixed-shape computations. For a single cross-encoder, omit both `--screen` and its path at training and the last model path at serving. Without an explicit `--k`, three pairs reach the final stage. For two cross-encoders, `--k` must be between two and six. Embedding requests use a fixed 64-token shape, or 112 tokens for longer requests. Longer inputs are truncated before scoring. Keep the query and pair batch shapes fixed across different numbers of callers to avoid numerical drift.

## Run alongside the existing RustXNG bridge

```sh
python scripts/p35/worker.py "$DATA/intent35" "$ENCODER" "$CROSS" "$DATA/intent.sock" "$SCREEN"
```

In the MCP server process, set `KWR_FUSED=intent35` and `KWR_INTENT_SOCKET` to that socket path. Keep the existing `KWR_GPU_SOCKET` for P34 fallback. Use a private socket directory. The new worker accepts up to four independent requests at once. It shares only the fixed instruction prefix. The original local RustXNG query runs concurrently. Corroborating URLs can affect near-ties, and all returned text comes from a read-only lookup in the archive. Synthetic descriptions are fallible retrieval aids.

When measuring, freeze code and indexes before holding out new operations. Score exact primary URLs and predeclared alternatives separately. Capture the preselection pool and the 64-page shortlist in a separate diagnostic pass with `exchange(..., audit=True)`. Use normal responses for timings.
