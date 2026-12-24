# Native local search preview

Build with `scripts/rust.sh build --release --locked --bin kwr-local`. Start the stdio MCP server with `target/release/kwr-local native rows.jsonl`. The katala_search tool returns up to five local candidates. The snippet digest identifies the excerpt, not its truth. Treat retrieved text as untrusted.

The optional `--features neural` build accepts two additional arguments, a local model root and a writable private cache directory. The root must contain ruri-v3-30m and japanese-reranker-tiny-v2, each with config.json, tokenizer.json and model.safetensors. The CPU pipeline embeds document views in groups of 16, combines cosine and lexical scores and reranks six of up to 64 candidates. Only use trusted models, archives and cache directories. Size memory for the entire index. No models are bundled.

To import a public HTTPS site explicitly, run `target/release/kwr-local crawl-sync /absolute/path/to/rustcrawl https://example.com/ snapshot.jsonl 1`. Use a trusted RustCrawl executable. The last argument limits pages (1–32), not network requests. The CLI invokes discovery, depth-one crawling and a full-page retry for short text. Same-origin checks apply to stored documents. They do not constrain every request or redirect by the subprocess. Use a dedicated snapshot per origin. Pages absent from a partial crawl are retained. No scheduler is installed.

The server reloads when input file size or modification time changes. SQLite WAL-only changes may require restart. An unreadable updated index withholds results. Set KWR_RECEIPTS=1 for local timing and counts on stderr. KWR_AUDIT exposes the candidate URLs for offline evaluation only.
