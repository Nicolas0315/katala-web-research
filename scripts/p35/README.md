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

## P36 optional routing for unnamed operations

Complete the build above with `--k 2 --screen "$SCREEN"`. For this variant, use a private UTF-8 JSON object in `background.json` with two arrays of distinct Japanese operations. Use `everyday` for unrelated requests such as directions or recipes and `other` for technical questions outside the five families with the product omitted. Use past training material only. Keep both sets separate from the ranked examples and evaluation. They teach the router when to return to ordinary local search. The index and the historical training file must match the digests used by the existing rankers.

```sh
python scripts/p35/routing.py "$DATA/intent35" "$ENCODER" "$DATA/train.json" "$DATA/background.json"
# To use only the three base views, omit the two optional passage commands below.
# For passage search keep the original read-only katala.db next to intent35.
# Set DATA to ARCHIVE_ROOT, or link DATA/katala.db to that exact archive.
PYTHONPATH=src python scripts/p35/segments.py "$DATA/katala.db" "$DATA/intent35" "$ENCODER" "$DATA/intent35/segments" \
    --localized "$DATA/linux-focused.jsonl" "$DATA/docker-focused.jsonl" "$DATA/rust-focused.jsonl"
python scripts/p35/passage_rank.py "$DATA/intent35" "$ENCODER" "$DATA/train.json"

KWR_FUSED=intent36 python scripts/p35/worker.py "$DATA/intent35" "$ENCODER" "$CROSS" "$DATA/intent.sock" "$SCREEN"
```

The optional passage index scores up to 12 sections per page and each distinct operation description independently. The page receives its best matching passage score in each view. Its compact ranker consumes these scores alongside lexical overlap and the base views. It learns from the same historical queries with and without a product. Pass only complete product sets to `--localized`. To include NumPy, run the focused generation loop with `numpy` added and pass its additional file here. Omit the flag and its paths to use the existing operation descriptions alone. A populated `segments` directory requires both build steps. Missing weights, a changed archive or mismatched component hashes prevent loading.

For an additional view of long manuals and browser API receivers, insert the following step after building the segments and before fitting the passage ranker. The release build also uses NumPy focused descriptions in the previous step. The supplemental files are separate from the original goal index. The generator reads the first 1,000 cleaned characters for each manual and the owner interface description alongside each API member. Run the generation loops only on a trusted local archive.

```sh
set -eu
for host in docs.kernel.org docs.docker.com member; do
    input="$DATA/$host-source.jsonl"
    output="$DATA/$host-descriptions.jsonl"
    if test ! -f "$input"; then
        python scripts/p35/profiles.py "$DATA/intent35" source "$host" "$input"
    fi
    case "$host" in
        member) checkpoint="$GENERATOR"; style=member; batch=40; limit=384; tokens=90 ;;
        *) checkpoint="$FOCUSED"; style=manual; batch=16; limit=160; tokens=96 ;;
    esac
    while true; do
        python scripts/p35/generate.py "$checkpoint" "$input" "$output" \
            --style "$style" --tokens "$tokens" --batch "$batch" --limit "$limit"
        test "$(wc -l < "$output")" -eq "$(wc -l < "$input")" && break
    done
done
python scripts/p35/profiles.py "$DATA/intent35" vectors "$ENCODER" \
    "$DATA/docs.kernel.org-descriptions.jsonl" "$DATA/docs.docker.com-descriptions.jsonl" "$DATA/member-descriptions.jsonl"
```

Build the passage ranker after the last change to the segment directory. Rebuild into a fresh directory if an input changes. Each new vector represents one article with its receiver, alternate description or type context. The learner combines it with the original views before the 64-page cut. A generated description can be mistaken. Returned snippets always come from the official archive.

The adaptive encoder reuses only the constant instruction prefix. It groups suffixes by length without mixing requests, retains the last token of exceptionally long requests and preserves the original 112-token input cap. The lightweight multilingual comparison covers eight candidates in this mode. The final pair scorer uses up to 55 query tokens for a 140-token pair, keeping both ends of longer requests. Collection names, requested ownership, event recipients and negative conditions can affect the ranking. Equal NumPy alias bodies are consolidated at the 16-page cut. Unstable Rust declarations incur a small penalty unless explicitly requested. Very short unnamed questions require additional evidence before using the specialist path.

Set `KWR_FUSED=intent36` in the MCP server as well. Use the same private socket paths as above. Keep routing.json and routing.npz with the index. To revert to P35, restart the worker and the client with `KWR_FUSED=intent35`. Removing the optional configuration restores ordinary search.

For a Japanese operation without an explicit product or identifier, the router combines character n-grams, query embeddings, document similarities and technical terms. It can decline the query, select one family, or keep two close families in a shared pool of up to 64 shortlisted URLs. A single family adds context to the internal text comparisons. A change in product can change the meaning of a short request. Supply an explicit product when the intended library is ambiguous. Unrelated requests can still be misclassified.

Direction, ownership, count, repetition, the event receiver, constructor versus result, and data type versus attribute provide soft preferences. The final comparison is request-dependent. A lead of at least 1.0 screening points skips the final cross-encoder if three stages agree on the first result. A lead of 1.4 suffices when they disagree. For closer results it compares the first two pages and adds a third within one point of second and three points of first. These internal scores are relative ranking signals. Each request has its own budget. Large batches are split to keep floating-point reductions consistent. A local RustXNG lookup runs when its maximum score bonus could affect order. When it is skipped, the result metadata omits RustXNG corroboration.

Run `PYTHONPATH=src python -m unittest discover -s tests -p 'test_intent3[56].py'`, `PYTHONPATH=src python -m unittest discover -s tests -p test_segments.py` and `PYTHONPATH=src python -m unittest discover -s tests -p test_context_rank.py` in the model environment and `scripts/verify.sh` in the project environment. For validation, keep named and unnamed inputs separate. Include abstentions and empty responses in the denominator. Check that isolated, synchronized and mixed requests return the same ordered URLs. Report the median and the 95th percentile including local transport time, with worker startup measured separately.

## Optional paired screening for P36

For the paired path, prepare the passage profiles, purpose vectors and compact multilingual model above. Set `JAPANESE` to the trusted local `hotchpotch/japanese-reranker-small-v2` checkpoint with its original configuration, tokenizer and safetensors. Use the same tokenizer as the base checkpoint. Place additional historical intents in `more.json` with the same schema as `train.json`. Keep new evaluation questions separate from both files. The first set supplies named operations and the second supplies operations with the leading product removed.

```sh
python scripts/p35/fit_japanese.py "$DATA/intent35" "$JAPANESE" "$ENCODER" "$DATA/train.json" "$DATA/more.json"
python scripts/p35/other_scope.py "$DATA/intent35" "$ENCODER"
KWR_FUSED=intent36 python scripts/p35/worker.py "$DATA/intent35" "$ENCODER" "$CROSS" "$DATA/intent.sock" "$SCREEN" "$JAPANESE"
```

The training command creates a new `intent35/japanese` directory. Use a clean copy for each build. It learns on retrieved matches and competing pages, skipping questions without a match among the first twelve. Additional archive pages outside the five families supply a check on unnamed requests. They can cause fallback to the ordinary engine. They never enter the specialist shortlist. Passing the final model argument requires the new weights, the profile index and the remaining-page vectors. Omit the argument to keep the previous single-screen path.

The Japanese encoder reads the first eight candidate pairs with localized descriptions. A multilingual model sees the first four in the new order with their original summaries. The prior and explicit conditions are shared. A lead of 0.4 points suffices to skip the final comparison when both models favor the same page. Otherwise the threshold is 0.8. When the lead is smaller, the final model compares two candidates plus the third if it is within 1.35 points of the second. In diagnostics, `screen` is the input to the first model and `paired` contains the four revisited URLs. The fifth candidate retains its position from the first comparison. RustXNG may still reorder close scores.

Run `PYTHONPATH=src python -m unittest discover -s tests -p test_paired_screen.py` in the MLX environment. Keep measurements of training, model selection and previously unseen operations separate. Replays of any inspected failures are development results.

## Optional expanded operation index

Start with a completed paired index, including the other-page vectors and the original archive. Keep the same training and background files. Stop the worker before building. Use a clean copy of the paired index so readers cannot encounter a partial build. The generation step needs the local 14B model in `FOCUSED` and the 4B model in `GENERATOR`. The example uses the MLX environment from the earlier steps.

```sh
set -eu
export USE_TORCH=0 TOKENIZERS_PARALLELISM=false PYTHONPATH=src
guides="$DATA/guides"
for topic in numpy rust docker linux background; do
    checkpoint="$FOCUSED"
    if test "$topic" = background; then checkpoint="$GENERATOR"; fi
    while true; do
        python scripts/p35/guide_inputs.py "$topic" "$DATA/intent35" "$checkpoint" "$guides"
        count=$(wc -l < "$guides/$topic.jsonl")
        total=$(wc -l < "$guides/$topic-input.jsonl")
        test "$count" -lt "$total" || break
    done
done
python scripts/p35/expand_index.py "$DATA/intent35" "$ENCODER" "$DATA/train.json" "$DATA/more.json" \
    "$DATA/background.json" "$guides/background.jsonl" "$guides/numpy.jsonl" "$guides/rust.jsonl" \
    "$guides/docker.jsonl" "$guides/linux.jsonl"
KWR_FUSED=intent36 python scripts/p35/worker.py "$DATA/intent35" "$ENCODER" "$CROSS" "$DATA/intent.sock" "$SCREEN" "$JAPANESE"
```

Each generation process writes up to 160 foreground pages or 320 background pages. Pass `--prepare` to `guide_inputs.py` to check the generation input without running the model. Use a fresh output directory if the source, checkpoint or instructions change. The generator, training labels and evaluation data are unnecessary at query time.

The new `expanded` directory enables two additional views of each document and a six-class model. Unnamed Japanese goals can end in a request, a dictionary-form verb or a compact action phrase. This eligibility check only admits a query to the router. The sixth class represents archived material outside the five searchable families. It may reject an implicit match. An explicit product remains eligible through the existing route. The builder requires one record per source URL, even for an empty translation. Order, hashes, shape and vector norms are checked before use. Rebuild from the original archive if the checks fail. Use the earlier paired copy to roll back.

The Japanese scorer reads eight candidates. On API pages it includes the expanded operation notes. For long manuals it keeps the original training order, with the new descriptions available during retrieval. When the winner changes or the top two scores are less than three points apart, the multilingual scorer rechecks three candidates. With these richer inputs the final comparison uses half the original thresholds. It runs when the gap falls below 0.2 with agreement or 0.4 with disagreement. It can include a close third page as above. It adds 0.1 times each of the final logit and the projection, keeping the explicit cues counted once. In diagnostics, `paired` lists the three candidates after screening. `multilingual` is empty if this comparison was skipped. No generated answer is sent to the client.

### Incremental inputs and routing

When adding pages to the archive, repeat the base embedding, routing and model builds in a fresh directory. You can reuse generated notes for unchanged inputs. Supply separate files for old and new records to `profiles.py ... vectors` or append the additional files to the `expand_index.py` command. Each file must have one source family and one generation stamp. The combined records must cover each included profile family exactly once and all four guide families exactly once for the expanded index. Keep empty records for pages with no reliable description. Regenerate the notes if their source text, generator or instructions have changed. Compare the saved input records with the rebuilt inputs before reuse. A matching URL alone cannot establish freshness.

For the expanded index, a strong match to a Japanese purpose can restore an implicit route when the six-way text classifier agrees with the domain and both the embedding and the competing pages support it. Explicit exclusions still apply. Opposing operations are considered before the 16-page cut. Docker guide topics provide additional evidence at the 64-page cut, independently of command actions. For Rust, a one-hop archive redirect can defer a duplicate only when its destination is already present. Experimental declarations sharing the filename of a stable result receive a larger penalty unless experimental or poisoning semantics were requested. These adjustments never fetch a redirect or rewrite the returned URL.

Run `PYTHONPATH=src python -m unittest discover -s tests` in the model environment. To compare variants, keep the archive, accepted URLs, timing boundary and caller count fixed. Check candidate recall before and after the 64-page cut, first and top-five accuracy, route fallback, and both median and tail latency.
