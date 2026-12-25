# Native local search preview

Build with `scripts/rust.sh build --release --locked --bin kwr-local`. Start the stdio MCP server with `target/release/kwr-local native rows.jsonl`. The katala_search tool returns up to five local candidates. The snippet digest identifies the excerpt, not its truth. Treat retrieved text as untrusted.

The optional `--features neural` build accepts two additional arguments, a local model root and a writable private cache directory. The root must contain the selected encoder (ruri-v3-30m by default) and japanese-reranker-tiny-v2, each with config.json, tokenizer.json and model.safetensors. The CPU pipeline embeds document views in groups of 16, combines cosine and lexical scores and reranks five, eleven or fourteen of up to 64 candidates according to the leading score gap. Only use trusted models, archives and cache directories. Size memory for the entire index. No models are bundled.

To import a public HTTPS site explicitly, run `target/release/kwr-local crawl-sync /absolute/path/to/rustcrawl https://example.com/ snapshot.jsonl 1`. Use a trusted RustCrawl executable. The last argument limits pages (1–32), not network requests. The CLI invokes discovery, depth-one crawling and a full-page retry for short text. Same-origin checks apply to stored documents. They do not constrain every request or redirect by the subprocess. Use a dedicated snapshot per origin. Pages absent from a partial crawl are retained. No scheduler is installed.

The server reloads when input file size or modification time changes. SQLite WAL-only changes may require restart. An unreadable updated index withholds results. Set KWR_RECEIPTS=1 for local timing and counts on stderr. KWR_AUDIT exposes the candidate URLs for offline evaluation only.

## Operation intent and evidence

Run `kwr-local fit-intent train.json > model.json` with a JSON array of objects containing query and url strings. Keep training data and the model private. Set KWR_INTENT_MODEL to the resulting file before launching native mode. Restart after replacing it. The optional classifier learns domain preferences from character n-grams. It abstains on little evidence or a small margin. It does not filter domains.

The evidence_policy field never authorizes an answer by itself. With no candidates, abstain. If the leading excerpt lacks two matching terms, seek more evidence. Otherwise verify the underlying source before quoting. This overlap heuristic does not test entailment.

Run `kwr-local expand new.jsonl base.jsonl snapshot1.jsonl snapshot2.jsonl` with prefiltered HTTPS snapshots from crawl-sync. Existing records win and existing output files are never overwritten. This is for adding sources only. Regenerate the base to remove old or withdrawn pages. For periodic refresh keep per-origin snapshots separate. Each crawler invocation has a 120 second deadline and a 64 MiB output limit.

## Auditing candidate selection

The native path adds bilingual operation, object and condition signals. It uses rare term coverage within the 64 retained documents before selecting the cross-encoder batch. These are soft signals. KWR_AUDIT adds both candidates and shortlist to the result. Neither list is evidence of a verified answer.

Build the measurement driver with `scripts/rust.sh build --release --locked --example native_trace`. Use a trusted local native binary, a private cache and a separate warmup set. Each labels file is a JSON array of objects with id, query, topic and gold (an array of acceptable URLs). Use unique IDs. The total request count must be divisible by four.

```sh
target/release/examples/native_trace /absolute/path/to/kwr-local index.jsonl models cache intent.json warmup.json labels.json 6 >trace.json
target/release/kwr-local score-trace labels.json trace.json
```

The driver measures four persistent stdio workers with a barrier before each group. It excludes startup and warmup. Only the question text is sent to search. The scorer checks repeated rankings for stability and reports hit counts for the first round and latency in milliseconds across all rounds. Fragments are ignored. Trailing slashes are significant. A missing shortlist in older traces is reported as null. Keep local traces private.

## Learning from earlier mistakes

The optional path ranker learns Japanese character n-gram associations with English terms in URL paths. For each historical query whose first result was wrong, it strengthens terms unique to the gold path and subtracts terms unique to that first result. Repeated rounds count once. It adjusts positive retrieval scores before the 64-document cutoff. It cannot translate arbitrary text. The cross-encoder now uses up to 32 tokens per pair to bound the cost of the larger shortlist.

Use trusted local files in a private directory. The ranker can retain fragments of queries. The training array contains query and url strings. Each additional pair consists of labels and their recorded trace. Use held-out labels only in the isolation check and the final evaluation.

```sh
kwr-local fit-ranker train.json old-labels.json old-trace.json >ranker.json
kwr-local check-split held-out.json train.json dev.json old-labels.json
export KWR_RANKER="$PWD/ranker.json"
kwr-local native index.jsonl models cache
```

The trace driver passes KWR_RANKER through when set. Restart after changing the model. The split check compares trimmed queries and parsed URLs without fragments. Check semantic duplicates and language/version aliases separately.

To add independently prepared translations without replacing source titles, use `kwr-local annotate snapshot.jsonl part1.tsv part2.tsv >enriched.jsonl`. Each TSV line contains the zero-based input row, a tab and the new search hint. Supply exactly one nonempty hint per row. The tool appends hints to intents. It does not translate, fetch or verify the text. Always use a new output file.

## Multilingual search and body ranking

Set KWR_ENCODER=e5-small to load a local multilingual E5-small BertModel in the e5-small subdirectory. It uses query and passage prefixes, masked mean pooling and a separate cache key. KWR_ENCODER=ruri keeps the default. Run each encoder against the same documents, without reusing the final evaluation labels for tuning. The trace driver forwards both KWR_ENCODER and KWR_BODY_MODEL.

In neural mode the first 52 combined candidates are protected (48 with hybrid, which adds a second dense channel). Each of the dense, lexical and intent channels may contribute up to four additional unique hits from its first 16. Remaining slots are filled from the combined order up to 64. The intent channel uses positive operation and domain signals with lexical support. The ranker runs after candidate selection.

To train the optional pairwise model on historical mistakes, use a flat JSONL corpus with url, title and content or summary, then supply one or more pairs of historical label and trace files. Use files generated with the same corpus and keep outputs private.

```sh
kwr-local fit-body index.jsonl prior-labels.json prior-trace.json >body.json
export KWR_BODY_MODEL="$PWD/body.json"
kwr-local native index.jsonl models cache
```

The model learns five weights from title overlap, excerpt overlap, longer character sequences, leading text and operation agreement. Training uses the first 360 characters of each document and the first trace round. Other accepted URLs are excluded from negatives. The first accepted URL supplies the positive passage. Restart to change weights. The extra term sets cost memory. The score-trace output also includes counts by label topic. Labels without a topic are grouped under the empty string.

## Shared snapshot and hybrid retrieval

Run `kwr-local enrich new.jsonl rows.jsonl hints.tsv` to append Japanese hints to intents. Each TSV record contains a zero-based source line number and at least two nonempty fields (heading or summary and operation). Keep the input order fixed. Duplicate and unmatched records fail. The output must be new.

With the neural build and both model directories installed, run
`KWR_ENCODER=hybrid RAYON_NUM_THREADS=8 kwr-local native-shared new.jsonl models cache`.
Hybrid adds E5 retrieval to Ruri. The cross-encoder also compares leading passages for a small subset. Extra computation can increase latency.

One stdio client can multiplex four requests with distinct JSON-RPC IDs. Match responses by ID because completion order varies. Four workers share one read-only index and a queue of eight pending requests. Restart after changes to the snapshot or models. Size or modification time changes cause search errors until restart. Same-size changes preserving timestamps may go undetected. Use immutable files. Set KWR_SHARED=1 with native_trace to exercise this configuration. Unset it for four independent processes.

## Conditional ranking and trace diagnostics

A match on an object together with an operation or constraint receives an extra soft score. This includes array axes, missing values, backup and restoration. Neural reranking uses the first two scores to set a floor of 5, 6 or 8 entries. Candidates within 0.017 of fifth place can expand the batch up to 14 entries. With `KWR_WIDE_RERANK=1`, the floors are 7, 8 or 10, the tolerance is 0.024 and the cap is 16.

The score-trace JSON includes ranks in label order. Each entry records the first matching candidate, shortlist and final rank (one-based, null if absent or unaudited). Fragment variants are treated as the same page. Use the aggregate shortlist field to check whether that stage was audited.

The body trainer counts incorrect pages above the first accepted result twice and uses at most five results. Keep training traces separate from evaluation. Rust and NumPy pages receive extra lexical weight for short excerpts around signatures and parameter or return headings. Hybrid mode loads the reranker only for the primary encoder.

Run `kwr-local latency-csv labels.json trace.json` to validate the trace and export round, one-based label position and milliseconds. The numeric position follows label order.

## Adaptive retrieval and coverage checks

Use `kwr-local audit-index rows.jsonl` for per-host indexed counts and counts of excerpts shorter than 140 characters. This does not measure completeness against a live documentation site. NumPy and PostgreSQL lexical fields now emphasize path components and lines containing parameter, return or syntax headings. Query expansion adds English terms after negative clauses have been removed.

Set KWR_ENCODER=adaptive to load and run E5 only when the gap between the best two Ruri similarities is below 0.004. This heuristic saves inference work on separated results but retains E5 after first use. Set KWR_PROFILE=1 on native_trace for a final resident-memory sample from /bin/ps and a count of secondary calls on stderr. The sample is in KiB and is not a peak. Older servers without secondary_e5 telemetry cannot report this count.

## Local contrast training and delayed E5 startup

Use `kwr-local refresh-numpy input.jsonl snapshots rebuilt.jsonl` for flat rows. Store trusted official UTF-8 snapshots as the lowercase SHA-256 of the exact page URL plus .html. Only short NumPy rows with a longer article are updated. Keep a separate destination. This command processes local files and does not fetch URLs.

Run `kwr-local contrast-pairs labels.json trace.json > pairs.json` with historical training data only. Additional label/trace pairs are accepted. Set KWR_CONTRAST to the resulting local file to fit bounded diagonal weights for primary query embeddings at startup. The encoder weights are frozen. Do not publish queries or traces. With KWR_BODY_MODEL configured, set KWR_PASSAGE_RESCUE=1 before loading the index to reconsider four of 64 candidate slots using up to 24 additional pages. This experiment is off by default. Compare ranking quality and latency on the same held-out queries before enabling it.

Adaptive mode now loads E5 once on the first ambiguous request. That request can be slow. Concurrent callers wait for initialization and a load failure requires restart. Keep models and cache paths stable. The score-trace output includes MRR@5 and counts of missing candidates and pre-reranking losses.

## P10 evaluation and retrieval

Set `KWR_DOMAIN_RECOVERY=1` before loading the index to enable experimental domain weighting, embedding text changes and query boosts together. The default preserves the previous ranking path. The native trace driver forwards this setting. Compare Hit@1, MRR and latency on the same held-out questions and keep a separate embedding cache for each setting.

With this option, for Python, React and NumPy the index adds a cleaned opening passage and tokenized path. A Japanese object cue can boost one of these hosts. Conflicting cues abstain. No documents are excluded by this rule. Rebuild embeddings before measuring warm queries. For the recovery configuration keep KWR_CONTRAST and use the earlier validated KWR_BODY_MODEL file. The model choice is explicit and no weights are embedded.

Run `kwr-local fetch-numpy rows.jsonl snapshots` before refresh-numpy to download missing short-page snapshots. Only HTTPS NumPy documentation HTML paths are accepted. Redirects are disabled. Existing snapshots are kept. Use a fresh directory for a full refresh. The command stops on HTTP or content errors and does not replace the input file.

On systems with /bin/ps, KWR_PROFILE=1 samples the child processes every 300 ms and includes the final sample in sampled_peak_kib. A short spike can be missed. Run `kwr-local compare-traces labels.json run1.json run1.profile run2.json run2.profile` to produce an array of per-run metrics in argument order. Provide the matching profile from each trace invocation. The command checks call counts but cannot detect switched profiles with equal lengths.

## First-place reranking and CSV evaluation

Set KWR_WIDE_RERANK=1 to try a wider neural reranking budget (7–16 instead of 5–14 when enough candidates exist). Compare latency and first-place accuracy separately from the other options.

With KWR_SQLITE_TERMS=1, SQLite reference pages index underscore-separated identifiers as words. This also expands Japanese queries across the whole index. The expansions cover statements, column values, connection modes and journaling. Use a corpus containing the relevant API references.

Run `kwr-local fit-first rows.jsonl previous-labels.json previous-trace.json > first.json` on historical data. For each incorrect winner this trains a pairwise comparison against the first accepted URL. Set KWR_FIRST to this file to reorder only the five finalists. The model is optional. Do not reuse these labels to estimate generalization.

Run `kwr-local rank-csv labels.json trace.json` to export candidate, shortlist and final position in label order. Position and question numbers are one-based. Missing positions are empty. Use score-trace to distinguish unaudited shortlists. Use latency-csv for individual requests and compare-traces for multiple runs.

### P12 local experiments

* Use `enrich OUTPUT INPUT TSV...` with reviewed SQLite Japanese hints, then
  `fit-index-intent INDEX >intent.json` to train a route classifier. Counts
  are rebalanced by inverse square root of class mass with a 5x cap.
* `fit-domains INDEX LABELS TRACE [LABELS TRACE ...] >domains.json` trains
  host models on tuning runs only. Set KWR_DOMAINS to this file alongside
  KWR_BODY_MODEL. Matching hosts get 25% local and 75% global passage
  prediction. Unseen hosts retain the global prediction.
* `make-labels CANDIDATES INDEX` reads a pre-screened ordered JSON array of
  id, topic, query and url objects. It selects twenty items per topic for
  five topics. Check language and intent manually and run check-split against
  every training and development set before collecting final traces.
* On Unix, start `serve-local INDEX` with an immutable JSONL snapshot.
  Give each trusted local MCP client the command `kwr-local bridge PATH`
  with the printed socket path. Four threads share the index. The bridge
  forwards newline-delimited requests up to 64 KiB, one socket per request,
  and drops notifications. Restart and reconnect after replacing the index.
  A forced shutdown may leave a private temporary directory behind.
  This lexical smoke test is separate from native-shared neural latency.

### P13 operation matching

Set KWR_OPERATIONS=1 to expand selected Japanese numerical queries after
negation handling. English operation aliases feed lexical retrieval. For
numpy.org, distinct matched groups in URL concepts also adjust candidate and
final scores. Synonyms in one group count once. The flag defaults to off.

For evaluation, run `join-operations ITEMS ANSWERS HTTP_STATUS` and pass
the resulting JSON to make-labels. ITEMS is an array with product and url.
Each answer line starts with the first ten lowercase hexadecimal digits of
the SHA-256 digest of the UTF-8 URL, followed by whitespace and the Japanese
request. The key aligns rows after reordering and is not authentication.
HTTP_STATUS lines contain original URL, status and effective URL. Only
unchanged 200 responses qualify. Duplicate keys are errors. Inspect the
remaining prompts for ambiguity and run check-split before evaluation.

### P14 candidate retention

KWR_RETENTION=1 is experimental. When KWR_OPERATIONS=1, a classifier vote
with margin at least 0.18 gates the numerical expansion. Without a decisive
vote only more specific numerical phrases qualify. In neural search, the
strongest dense and lexical results and up to six results from a confidently
predicted host can re-enter the 64 candidates. The dense and lexical leaders
are also protected at the shortlist boundary (floor 11 when available).
These protections precede any optional passage rescue and do not pin the
final top five. Defaults are unchanged.

For a held-out operation set, pass prior label files after the corpus in
`make-labels CANDIDATES CORPUS PRIOR_LABELS...`. This mode excludes prior
questions, prior canonical gold pages and exact indexed hints, applies the
operation filter and requires たい. It retains input order within topics.
Still run check-split with the training data and all prior evaluations.
In compare-traces, lost_after_rerank counts audited shortlist hits outside
the top five, and rss_mib is the sampled peak KiB divided by 1024.

### P15 local context experiment

Use `kwr-local fit-context INDEX LABELS TRACE [LABELS TRACE ...]` on a
trusted JSONL snapshot and disjoint training rounds. Redirect stdout to a
local JSON file and point KWR_CONTEXT to it. Do not use holdout traces.
The model learns pairwise weights from the gold document and up to five
retrieved negatives per question. Each indexed document contributes
Japanese trigrams from the first 650 body characters, title, and operation
hints. The score includes title cues for similar types such as masked and
record arrays. Additional final scoring requires multiple hits from a host.
This is a lexical supplement to the existing neural index. No new embedding
model is required. With retention enabled the experimental rerank budget
is 9 to 13 items when available. Without KWR_CONTEXT the ranking policy
is unchanged. The first-place model can reuse cached passage features.

`kwr-local pool-traces LABELS FIRST SECOND` pools two equal-sized runs
only when every repeated candidate list, shortlist and result order agrees.
It computes median and p95 over all requests, not over the two medians.

### P16 calibration and section retrieval

Set KWR_CALIBRATE=1 to reduce context influence on MDN and blend local
passage predictions at 10% on MDN, 40% on NumPy and 25% elsewhere. If at
least three of the five leading shortlist entries are MDN Web API pages,
those entries retain top-five membership but may change order. This can
also preserve mistakes, so compare with the option off.

KWR_SECTIONS points to a trusted, read-only SQLite snapshot with
pages(url,content). At index load, the engine extracts sections from
docs.kernel.org pages already in the corpus using headings ending in ¶.
English keywords and a small Japanese glossary score headings and body
terms. The best section can adjust a positive page score and supply a
snippet. URLs remain page-level. Restart after replacing this secondary
snapshot. Both options are off by default.

After make-labels and check-split, use `blind-queries LABELS` to emit an
evaluation file with only id and query for five groups of twenty. Run
native_trace with this file instead of the answer key. Score the recorded
trace with the original labels in a separate step. This separates data
flows but does not enforce filesystem permissions or prevent URL guessing
from hashed identifiers.

Use `paired-traces LABELS BASE1 BASE2 TEST1 TEST2` with the answer key and
the two runs of each configuration. The Rust scorer checks round counts
and prediction stability, then emits pooled metrics and gained/lost IDs
for candidate recall, top five and first place.

### P17 opt-in ranking experiment

Use `fit-misses INDEX LABELS TRACE [LABELS TRACE ...]` on training or
development data only. Use audited traces with shortlists. The pairwise
context trainer compares missed answers against up to five shortlist
negatives if dropped early, or final negatives if dropped after refinement.
It repeats these pairs twice and three times respectively. Requests with
no results and no shortlist contribute no pairs. Set KWR_CONTEXT_PRIOR at training time for an 85% prior blend. Keep the original context
model for comparison.

Set KWR_CONTEXT to the new weights and KWR_RESCUE=1 alongside retention
to reserve a strong context match from the leading 32 candidates. The
experimental shortlist budget is 12 to 16 where available. Japanese action
and object cues are matched to Rust and Web API paths before and after
refinement. These cues supplement the existing semantic encoder.

For isolated scoring use `seal-labels LABELS` after make-labels, then
blind-queries on that sealed answer key. The stable query-based sort and
ordinal IDs remove source URL digests and topic blocks from the runner
input. Use the sealed key for check-split and scoring. Separate runner
input is not an OS sandbox.

### P18 ranking experiment

Set KWR_FUSION=1 with the P17 rescue, retention, context and neural
configuration to raise the shortlist floor to 16 (cap 18). The final
ranking adds a reciprocal-rank contribution from the first eight
pre-refinement hits and a bounded adjustment for opposing Japanese
actions matched to exact tokens in the final URL segment. This is
off by default. The existing protected Web API policy still applies.
The action rules cover a limited vocabulary and cannot resolve all
ambiguous requests.

Run kwr-local summary-md LABELS FIRST SECOND to render the pooled
metrics for two equal-length traces in Markdown. Use the same prompt
order in both traces and reverse the order of the tested binaries.
Report timings after warm-up separately from startup and generation.

### P19 preference experiment

Use kwr-local fit-top LABELS TRACE [LABELS TRACE ...] to train a
five-feature logistic preference model from audited top-five traces.
The trainer counts repeated rounds once and ignores questions with
no positive/negative pair. Keep evaluation labels out of training.
Set KWR_TOP to the resulting JSON file to opt in. Unset it for P18.

The experiment scores Japanese cues on up to 128 preliminary matches
before the 64-candidate cutoff. It uses MDN API event and return hints
from paths and short extracts, plus CSS and NumPy vocabulary. The
return hints are heuristic, not parsed type declarations. The final
stage blends pairwise scores on the top five with the existing ranking.

Run kwr-local domains-md LABELS BASE1 BASE2 TEST1 TEST2 to render a
per-topic Markdown comparison. Each trace pair must have equal round
counts, identical query order and stable predictions.

### P20 bilingual contracts and specialist routing

Run kwr-local extract-contracts ARCHIVE.db and redirect stdout to
contracts.json. This reads the local pages table read-only, extracting
Rust declarations and NumPy parameter and return sections from the first
4096 characters. The parser is heuristic and partial. Set KWR_CONTRACTS
to this file to load a sparse index of title, argument and return masks.
The shared 24-concept Japanese/English vocabulary supplements dense
retrieval. KWR_E5_GLOSS=1 optionally expands only the adaptive E5 query.
Leave it unset for the selected P20 configuration.

Run kwr-local fit-specialists LABELS TRACE [LABELS TRACE ...] with
audited training data, redirect stdout to a JSON file and set KWR_TOP
to its path. Each family with at least 32 within-family pairs gets a 50/50
blend of global and local weights. Routing uses the candidate URL.
Legacy flat weight arrays still work. Keep tuning and evaluation data
out of training. No archive, labels or fitted weights belong in Git.

### P21 section and reranking experiment

With the neural feature enabled, run kwr-local fit-guide INDEX MODELS
LABELS TRACE [LABELS TRACE ...] and redirect stdout to a local JSON
file. Use aligned historical traces from the same index. Training takes
the highest-scoring of up to three same-family incorrect top results
per positive. It learns per-family score multipliers for a frozen
Japanese tiny ModernBERT scalar head. It does not fine-tune encoder
weights. The scalar path uses the CLS output before softmax. A one-label
softmax gives constant scores. The trainer rejects entirely flat margins.

Set KWR_GUIDE to this file to activate the scalar reranker, learned
Japanese-to-title terms and kernel reStructuredText underline parsing
alongside rendered Sphinx headings (KWR_SECTIONS). Without KWR_GUIDE,
the legacy classifier remains in use. Term associations are limited
to the kernel section lookup. They may be ambiguous.

Use prompt-batches ITEMS to emit ten-item JSONL authoring requests.
Generation is external. After make-labels, seal-labels and blind-queries,
run audit-blind LABELS PROMPTS to enforce five balanced topics, unique
HTTPS pages, operation-only filtering and exact blinded input, plus
check-split for historical exclusion. Do not tune on the final traces.

### P22 optional retrieval and evaluation

Set KWR_PYTHON_PAGES to the local SQLite archive to index Python
reference text at startup. Only exact URLs in the primary corpus
participate. Sphinx paragraph markers (including function declarations)
and bounded chunks provide passage boundaries. Retrieval uses weighted
title/body postings and keeps the strongest passage per page. Up to two
pages from that path may displace tail candidates within the 64-page
budget. Snippets are bounded, and the archive is opened read-only.

KWR_XLM=1 selects the local mmarco-mMiniLMv2-L12-H384-v1 sequence
classifier under the models directory instead of the Japanese reranker.
Its logits do not use Japanese calibration. Both switches are off by
default. The multilingual experiment was substantially slower on CPU.

After check-split and recording two runs per version, use kwr-local
evaluate-pair LABELS BLIND BASE1 BASE2 TEST1 TEST2 to audit blinded
prompts, validate repeated rankings, pool response times and check the
95/85/70 percent and 50 ms targets. It validates recorded data, not the
concurrency setting. Use the four-stream native trace recorder.

### P23 opt-in experiments

- Set `KWR_DJANGO=1` with `KWR_PYTHON_PAGES` to include Django documentation from the same read-only SQLite database. Only URLs present in the main index participate.
- `KWR_TECH=1` matches Japanese operation and type terms against precomputed Rust and NumPy title/path features. These are heuristic bonuses capped at three matches.
- `KWR_COMPACT=1` limits adaptive wide reranking to 10–14 candidates unless a Rust reference appears in the first five.
- `KWR_SELECTIVE=1` loads mmarco-mMiniLMv2-L12-H384-v1 alongside the primary neural reranker. Only a gap below 0.002 between the two leaders triggers extra inference. This saves computation but still requires memory for both models. Do not combine with `KWR_XLM=1`. Check `selective_xlm_calls` in pooled evaluations (null for incomplete telemetry).

All switches default off. Keep tuning and final labels separate. The Rust join-operations command accepts multiple answer shards between the items and final HTTP status file.

### P24 ranking experiment

Set `KWR_RANK24=1` to score Rust integer widths, signedness, vector lanes and Rust/NumPy operator terms before shortlisting and again before evidence retention. Only the Rust and NumPy reference hosts are eligible. The bonuses are heuristic and may confuse ambiguous expressions. Default off.

`kwr-local operation-batches ITEMS` reads an array of URL and desc records and emits JSON lines of at most ten keyed excerpts each for offline question preparation. It does not submit excerpts. Use the returned keys with join-operations and keep evaluation labels separate.

### P25 specialist experiment

Use `kwr-local train-specialists LABELS TRACE [LABELS TRACE ...] > weights.json` with trusted historical labels and corresponding ranked traces. Pair IDs within each input pair. Training uses the first gold URL and first matching trace round, comparing it to incorrect same-domain results. The bounded margin updates produce separate Rust and NumPy weight vectors. Reserve separate tuning and evaluation sets.

Set `KWR_RANK25` to the local weights file and leave `KWR_RANK24` unset. The loader precomputes document features. Query-time bonuses are reused before shortlist selection and final evidence retention. Rust widths, lane counts, type and constant markers and NumPy array families and reverse operators are heuristic features. Other hosts receive no direct bonus. This experiment is disabled by default.

### P26 operator experiment

With KWR_RANK25 pointing to a trusted local model, set KWR_RANK26=1 to distinguish standard, reflected and in-place NumPy operations and Rust constant, trait and vector signatures. With compact fusion, the reranking limits are 10–12 slots (14–16 on Rust-heavy lists). Up to two high-scoring specialist matches can join the existing preferred list inside that budget. This heuristic cannot recover a page absent from the initial candidates. Use train-specialists-scaled with the same arguments as train-specialists to apply the 0.4 experimental multiplier in Rust.

### P27 retrieval experiment

Set KWR_RANK27=1 with the neural build to reward agreement in the top 48 of at least two retrieval channels. The first two consensus matches can enter the preferred list. The fusion shortlist uses a maximum of five distinct preferred documents and floors of 12 or 16 under compact or wider specialist settings. The candidate cap remains 64.

Use train-specialists-hard with the same historical label and trace inputs to emphasize similar high-ranked errors and skip duplicate canonical negatives. Supply its output via KWR_RANK25. All P27 changes are opt-in.

The extract-operations INDEX MANIFEST command joins an ordered JSON array of product and URL records to the local JSONL index. It emits bounded excerpts for operation-batches, rejecting duplicate manifest URLs and absent records. Keep selection and final labels separate from tuning.

### P28 evidence experiment

KWR_RANK28=1 extracts bounded argument, result and example text from available document bodies. It scores Japanese object, action and constraint cues against page signatures. With KWR_SELECTIVE=1 same-host leaders within 0.012 use these excerpts in the multilingual tie breaker. Other hosts use the existing 0.002 threshold. A shared host does not guarantee similar APIs.

Use select-sources INDEX RULES EXCLUDED_URLS to produce an ordered manifest for extract-operations. RULES is a JSON array of [topic, URL prefix, maximum count] triples. Earlier prefixes take priority. EXCLUDED_URLS is a JSON array of prior page URLs. Fragment variants are excluded together. Supply locale aliases separately. The command selects by a deterministic URL digest and reports availability. Verify page status and run check-split before evaluation. Balanced labels support five groups of twenty or ten groups of ten.

### P29 retrieval and paired runs

Enable KWR_RANK29=1 to search local React and TypeScript passages from KWR_SECTIONS (read-only SQLite, matching index URLs only), contrast Rust types, and retain infrastructure candidates within the existing limit. Missing pages are not downloaded. Keep this experiment disabled until validated on your workload.

Use exclude-sources LEGACY [LABELS ...] to merge a frozen URL array and later gold or training rows. Use filter-operations INPUT to reject additional non-procedural requests after join-operations. Review ambiguity separately. For trusted local binaries run native_trace compare BASE TRIAL NEW_DIRECTORY INDEX MODELS CACHE INTENT WARMUP BLIND ROUNDS. It rejects identical executables and runs baseline, trial, trial, baseline with KWR_RANK29 set only on trial. Use evaluate-pair on the resulting base, base2, trial and trial2 traces. Never pass the answer key to the trace runner.

### P30 retrieval experiments

Set KWR_RANK30=1 to build an additional in-memory BM25 index from document bodies and titles. The top six lexical matches compete within the existing 64 slots independently of dense scores. With KWR_CONTRAST, the encoder uses up to four similar historical query vectors to blend positive-minus-negative document directions into each query. This is an inference adapter and does not update the transformer checkpoint.

Run kwr-local mine-errors LABELS TRACE [LABELS TRACE ...] on training runs only. It takes the first same-origin error preceding any accepted URL in the first trace round for each query. Point KWR_ERRORS at the resulting JSON to learn signed query-to-route features used during final reranking. Keep these inputs private. With KWR_COMPARE30=1 the compare runner varies KWR_RANK30 instead of KWR_RANK29.

The optional command-docs MANIFEST command retrieves up to 200 lines of public Redis and npm documentation from their upstream GitHub repositories. Use one family and lowercase command name per line (for example, redis append or npm install). Output is JSONL. Capture it to a new temporary file and verify success before appending to a local index. Branch contents can change. Retain snapshot hashes for comparisons. No network requests occur during local search.
