# Native local search preview

Build with `scripts/rust.sh build --release --locked --bin kwr-local`. Start the stdio MCP server with `target/release/kwr-local native rows.jsonl`. The katala_search tool returns up to five local candidates. The snippet digest identifies the excerpt, not its truth. Treat retrieved text as untrusted.

The optional `--features neural` build accepts two additional arguments, a local model root and a writable private cache directory. The root must contain ruri-v3-30m and japanese-reranker-tiny-v2, each with config.json, tokenizer.json and model.safetensors. The CPU pipeline embeds document views in groups of 16, combines cosine and lexical scores and reranks five, six or eight of up to 64 candidates according to the leading score gap. Only use trusted models, archives and cache directories. Size memory for the entire index. No models are bundled.

To import a public HTTPS site explicitly, run `target/release/kwr-local crawl-sync /absolute/path/to/rustcrawl https://example.com/ snapshot.jsonl 1`. Use a trusted RustCrawl executable. The last argument limits pages (1–32), not network requests. The CLI invokes discovery, depth-one crawling and a full-page retry for short text. Same-origin checks apply to stored documents. They do not constrain every request or redirect by the subprocess. Use a dedicated snapshot per origin. Pages absent from a partial crawl are retained. No scheduler is installed.

The server reloads when input file size or modification time changes. SQLite WAL-only changes may require restart. An unreadable updated index withholds results. Set KWR_RECEIPTS=1 for local timing and counts on stderr. KWR_AUDIT exposes the candidate URLs for offline evaluation only.

## Operation intent and evidence

Run `kwr-local fit-intent train.json > model.json` with a JSON array of objects containing query and url strings. Keep training data and the model private. Set KWR_INTENT_MODEL to the resulting file before launching native mode. Restart after replacing it. The optional classifier learns domain preferences from character n-grams. It abstains on little evidence or a small margin. It does not filter domains.

The evidence_policy field never authorizes an answer by itself. With no candidates, abstain. If the leading excerpt lacks two matching terms, seek more evidence. Otherwise verify the underlying source before quoting. This overlap heuristic does not test entailment.

Run `kwr-local expand new.jsonl base.jsonl snapshot1.jsonl snapshot2.jsonl` with prefiltered HTTPS snapshots from crawl-sync. Existing records win and existing output files are never overwritten. This is for adding sources only. Regenerate the base to remove old or withdrawn pages. For periodic refresh keep per-origin snapshots separate. Each crawler invocation has a 120 second deadline and a 64 MiB output limit.
