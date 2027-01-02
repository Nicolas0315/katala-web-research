# web-research

![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white)
![SQLite FTS5](https://img.shields.io/badge/SQLite-FTS5-003B57?style=flat-square&logo=sqlite&logoColor=white)
![MCP](https://img.shields.io/badge/MCP-stdio-555555?style=flat-square)
![必須の外部依存なし](https://img.shields.io/badge/required%20dependencies-none-2ea44f?style=flat-square)
![License: MIT](https://img.shields.io/badge/License-MIT-yellow?style=flat-square)

Web を検索してページを読み、手元の SQLite に保存し、出典付きの報告書にまとめるコマンドラインツールです。保存した資料と手元の Git リポジトリは、あとから横断して検索できます。

*A local-first CLI that searches the web, archives pages in SQLite and writes evidence reports.*

[Quick start](#quick-start) • [Architecture](#architecture) • [Performance](#performance) • [Commands](#commands) • [Providers](#provider-posture) • [MCP](#mcp-tools) • [Docs](#documentation-map) • [日本語のローカル検索](#rustxng-と-codex-でローカル文書を検索する)

| 項目 | 内容 |
|---|---|
| 向いている場面 | 調べた Web ページを蓄積して再検索する。Web と手元のコードを並べて確認する |
| 検索先 | DuckDuckGo、GitHub、OpenAlex、RSS など。SearXNG、Brave、Jina も設定で追加 |
| API キー | なしで開始可能。一部の検索先だけ環境変数で設定 |
| 保存先 | 自分で選ぶ 1 個の SQLite ファイル |
| AI からの利用 | MCP サーバーとして 9 個のツールを提供 |
| 注意 | 取得した情報の正しさや新しさは保証しません。内容は別途確認してください |

## Quick start

```sh
git clone https://github.com/Nicolas0315/web-research.git
cd web-research
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e .

kwr doctor                                      # 使える検索先を確認
kwr plan "agentic retrieval source quality"     # 通信せずに検索の計画を作る
kwr collect "OpenAI Agents SDK handoffs" --limit 8 --read-top 3 --report reports/agents-sdk-handoffs.md
kwr query "handoff"                             # 保存した資料を検索
```

`kwr plan` の出力例：

```text
1. baseline: agentic retrieval source quality
2. official: agentic retrieval source quality official docs documentation
3. primary: agentic retrieval source quality GitHub arxiv paper benchmark
4. critique: agentic retrieval source quality limitations evaluation source quality
```

`search`、`read`、`collect`、`investigate` などは外部と通信します。`plan`、`query`、`repos` は手元だけで動きます。開発環境の確認には `scripts/verify.sh` を実行してください。

<details>
<summary>以前の名前 katala-web-research から移行する場合</summary>

2027年1月2日にリポジトリ名を `katala-web-research` から `web-research` に変更しました。コマンド名（`kwr`、`katala-web-research`）、Pythonパッケージ名、既定の保存先 `.katala-web-research/` は変わりません。既存のクローンの接続先は `git remote set-url origin https://github.com/Nicolas0315/web-research.git` で更新できます。

</details>

## Architecture

```mermaid
flowchart LR
    U["kwr CLI"] --> S
    M["MCP クライアント"] --> S["検索と順位の統合"]
    S --> W["Web の検索先<br/>DuckDuckGo・GitHub・OpenAlex ほか"]
    S --> R["ページの読み取り"]
    R --> A[("SQLite + FTS5<br/>保存と全文検索")]
    G["手元の Git リポジトリ"] --> A
    F["RSS・Atom・JSON Feed"] --> A
    A --> O["出典付きの報告書<br/>Markdown"]
```

| 領域 | 技術 |
|---|---|
| CLI と MCP サーバー | Python 3.11 以上。必須機能は標準ライブラリだけ |
| 保存と検索 | SQLite、FTS5 全文検索 |
| 検索結果の統合 | 検索先の状態を反映した Reciprocal Rank Fusion |
| 意味検索（任意） | ONNX Runtime、多言語 E5、Cross-Encoder。ローカル CPU で実行 |
| 移行中の実装 | Rust。現状は [対応表](docs/migration/parity.md) を参照 |

設計の詳細は [docs/design.md](docs/design.md) にあります。

## Performance

| 項目 | 実測値 |
|---|---|
| 手元の検索 `kwr repos query`（62 文書） | 0.10 秒 |
| 手元の検索 `kwr repos query`（3,100 文書） | 0.11 秒 |
| 索引の作成 `kwr repos scan`（3,100 文書） | 1.4 秒、保存先は 41 MB |
| 調査品質の固定評価 `kwr eval`（10 ケース） | 100 点（合格は 80 点以上） |
| Web 検索とページ取得 | 未計測（検索先と回線に左右されます） |

<sub>2027-01-02 に Linux（4 vCPU、Xeon 2.30 GHz）、Python 3.13 で測定。検索は 12 回の中央値で、コマンドの起動時間（約 0.10 秒）を含みます。3,100 文書は、このリポジトリを 50 個複製したものです。固定評価は検索計画などの決まった条件を確かめるもので、実際の検索結果の正しさを示す点数ではありません。過去の記録は <a href="docs/research-quality-benchmark.md">benchmark log</a> にあります。</sub>

## Commands

Search the web with a no-key default provider:

```sh
kwr search "agent web research tools" --limit 5
kwr search "agent web research tools" --provider meta --limit 8
kwr search "agent web research tools" --provider meta --json
kwr search "agent web research tools" --provider meta --limit 8 --enrich-top 3
kwr search "agent web research tools" --provider meta --limit 8 --highlight-top 5
kwr search "agent web research tools" --provider meta --limit 8 --candidate-multiplier 2
kwr search "agent web research tools" --category github --include-domain docs.github.com --exclude-domain gist.github.com
kwr doctor --check-searxng
```

Read a URL:

```sh
kwr read https://example.com --json
```

Search, read the top pages, store them in a local archive, and write an evidence report:

```sh
kwr collect "OpenAI Agents SDK handoffs" --limit 8 --read-top 3 --report reports/agents-sdk-handoffs.md
```

Search the local archive:

```sh
kwr query "handoff"
```

Register and query RSS, Atom, or JSON Feed sources in the local archive:

```sh
kwr feeds add https://example.com/feed.xml --archive ~/.kwr/research.sqlite
kwr feeds refresh --archive ~/.kwr/research.sqlite
kwr feeds query "agent research" --archive ~/.kwr/research.sqlite
kwr search "agent research" --provider feed --archive ~/.kwr/research.sqlite
```

Inspect domain-specific trusted source and bias metadata:

```sh
kwr sources list --domain security --json
kwr sources list --domain news --query-type media_bias
kwr sources match https://www.cisa.gov/known-exploited-vulnerabilities-catalog --json
```

Ingest GitHub Issues and PRs into a local project radar archive:

```sh
kwr issues ingest --owner Nicolas0315 --archive ~/.kwr/projects.sqlite
kwr issues query "aws p0" --archive ~/.kwr/projects.sqlite
kwr issues report --archive ~/.kwr/projects.sqlite --out ~/work/docs/project-radar/latest.md
```

Plan a bounded research search before fetching pages:

```sh
kwr plan "agentic retrieval source quality" --year 2026
```

Index local Git repositories into the same archive:

```sh
kwr repos scan ~/Documents/GitHub --archive ~/.kwr/research.sqlite
kwr repos query "web research provider" --archive ~/.kwr/research.sqlite
kwr repos query "web research provider" --repo web-research --path docs/ --archive ~/.kwr/research.sqlite
kwr repos query "repo:web-research path:docs/ web research provider" --archive ~/.kwr/research.sqlite
```

Build a combined brief from web search plus the indexed local corpus:

```sh
kwr brief "web research provider architecture" --archive ~/.kwr/research.sqlite --out reports/web-research-provider.md
kwr brief "web research provider architecture" --expand-queries --archive ~/.kwr/research.sqlite --out reports/web-research-provider.md
```

Run a full investigation pass: web search, local repo lookup, selected page capture, archive, and report:

```sh
kwr investigate "web research provider architecture" --archive ~/.kwr/research.sqlite --out reports/web-research-provider-investigation.md
kwr investigate "web research provider architecture" --expand-queries --archive ~/.kwr/research.sqlite --out reports/web-research-provider-investigation.md
```

Check provider availability:

```sh
kwr doctor
```

Show recorded meta-search engine health (failure rate, useful-result rate, p95 latency):

```sh
kwr engines --archive ~/.kwr/research.sqlite
```

Expand the citation graph around a paper, and read a URL through the archive cache:

```sh
kwr openalex expand https://doi.org/10.1038/s41592-019-0686-2 --direction referenced --limit 10
kwr read https://example.com/doc --archive ~/.kwr/research.sqlite --cache
```

Run deterministic research-quality evaluation:

```sh
kwr eval --out reports/research-quality.md
scripts/benchmark-research-quality.py --iterations 30 --out reports/research-quality-benchmark.md
```

Run the MCP stdio server:

```sh
kwr mcp
```

## Provider Posture

Default providers avoid secrets:

- `ddg`: DuckDuckGo HTML endpoint for general web search
- `feed`: local RSS/Atom/JSON Feed archive search
- `github`: GitHub REST search or `gh search repos` when the GitHub CLI is available
- `github_code`: GitHub REST code search with text-match metadata when `GITHUB_TOKEN` is set
- `jina-reader`: clean URL reading through `https://r.jina.ai/`
- `direct`: direct HTTP fetch with a conservative text extractor

Optional providers use environment variables only:

- `JINA_API_KEY` for Jina search
- `GITHUB_TOKEN` for higher GitHub REST API limits and `github_code` provider access. GitHub repository results include language, topics, license, stars, homepage, and clone URL metadata when the API returns them.
- `KWR_SEARXNG_URL` for a private SearXNG instance with JSON enabled
- `BRAVE_SEARCH_API_KEY` for Brave Web Search API. Optional `BRAVE_SEARCH_COUNTRY`, `BRAVE_SEARCH_LANG`, `BRAVE_UI_LANG`, `BRAVE_FRESHNESS`, and `BRAVE_SAFESEARCH` tune localization, freshness, and safety filtering. Large Brave requests page through the official `offset` parameter up to the API maximum.
- `OPENALEX_API_KEY`, `OPENALEX_MAILTO`, `OPENALEX_LANGUAGE`, `OPENALEX_YEAR`, `OPENALEX_FROM_DATE`, `OPENALEX_TO_DATE`, `OPENALEX_HAS_PDF`, and `OPENALEX_HAS_ABSTRACT` for optional OpenAlex scholarly works API identification, language filtering, publication-date filtering, and full-text/abstract candidate filtering
- `KWR_META_PROFILE` for metasearch profiles: `broad`, `docs`, `scholarly`, `code`, `fresh`, `local`
- `KWR_META_PROVIDERS` to override profile providers, for example `ddg,github,openalex,searxng`
- `KWR_SEARXNG_CATEGORIES`, `KWR_SEARXNG_ENGINES`, `KWR_SEARXNG_LANGUAGE`, `KWR_SEARXNG_TIME_RANGE`, `KWR_SEARXNG_SAFESEARCH` for SearXNG API pass-through. `time_range` accepts `day`, `week`, `month`, or `year`; `safesearch` accepts `0`, `1`, or `2`.
- `KWR_HTTP_TIMEOUT_SECONDS` to tune the default HTTP fetch timeout for providers and readers.

The CLI never writes those values into archives, reports, logs, or config files.

`meta` search records per-engine run health in result metadata: status, latency, result count, health score, and error kind. It uses that health score in Reciprocal Rank Fusion so a slow or failing engine is observable and cannot dominate consensus ranking.

## Local Repository Corpus

`kwr repos scan` indexes README, AGENTS, Skill files, project manifests, and small text docs from Git repositories under a root path. It skips `.git`, `node_modules`, caches, raw downloads, logs, sessions, build outputs, and vendored directories. Use `kwr repos query --repo NAME --path TEXT` or inline `repo:NAME path:TEXT` terms to scope local retrieval.

For a reviewed personal research result, index the association between an exact Git blob and an independently pinned receipt:

```sh
kwr repos evidence add --checkout "$CHECKOUT" --admit-personal example-lab/project:results/sample.json \
  --receipt "$RECEIPT" --receipt-sha256 "$RECEIPT_SHA256" --archive "$ARCHIVE" --json
kwr repos evidence check --checkout "$CHECKOUT" --admit-personal example-lab/project:results/sample.json \
  --receipt "$RECEIPT" --receipt-sha256 "$RECEIPT_SHA256" --archive "$ARCHIVE" --json
kwr repos query "$RECEIPT_SHA256" --archive "$ARCHIVE" --json
```

Select a private local archive. The operator supplies the trusted SHA-256 of the entire receipt and admits exactly one repository and literal path. The JSON receipt records a successful `result` (`PASS`, `VERIFIED` or `SUCCEEDED`), integer `exit_code` zero, `repository`, and full `commit_sha`. Its `actual_result.artifact` contains the same `repository` and `commit_sha`, plus `source_path`, full `git_blob`, `bytes` and `sha256`. Obtain the trusted receipt digest through the existing review or verification process.

The CLI reads Git objects locally and hashes the blob at the recorded commit. The archive retains identifiers, content digests, byte count and a versioned source URL. Repeating `add` preserves the first index entry. Each distinct commit and receipt has its own searchable link, even when two commits share the same blob. `check` opens the existing archive read-only and compares the record with a fresh local verification. This verifies the stored association without running the research project's software. Keep the original receipt and artifact available for subsequent checks.


The command is designed for a local repository corpus such as `~/Documents/GitHub`, but also works with any readable repository folder. If macOS blocks that folder with TCC permissions, grant terminal access and rerun the same command; no code change is needed.

## Research Briefs

`kwr brief` ranks web candidates by source quality heuristics and places local repository evidence next to them. Official docs and primary sources are surfaced before ordinary web pages, then the operator can use `kwr collect` to archive full pages for the final evidence trail.

## MCP Tools

The stdio server exposes:

- `kwr.plan`
- `kwr.search`
- `kwr.read`
- `kwr.query`
- `kwr.repos_query`
- `kwr.feeds_query`
- `kwr.brief`
- `kwr.investigate`
- `kwr.eval`

`kwr.read` and the pages `kwr.investigate` fetches only reach publicly routable hosts: loopback, private,
link-local and metadata addresses are refused, including via redirects and DNS answers. Those fetches
ignore `HTTP_PROXY`/`HTTPS_PROXY`.

The `archive` argument of the MCP tools must name a `.sqlite`/`.sqlite3`/`.db` file inside `.katala-web-research/`
(or inside `KWR_MCP_ARCHIVE_ROOT`, which the operator sets in the server's environment). Paths outside it are
refused, so a tool call cannot create or modify files elsewhere. The CLI `--archive` option is not restricted.

It follows the MCP tool discovery and invocation surface: `initialize`, `tools/list`, and `tools/call`.

See [docs/mcp-config-examples.md](docs/mcp-config-examples.md) for client config examples.

## Rust Migration Preview

A native Rust preview is being migrated with the Python implementation retained
as a compatibility reference. It currently supports local planning, source
registry matching, archive retrieval, feed registration and file/HTTP(S) refresh,
stored-feed and normal DuckDuckGo search, engine health, cached page hits, and copy-only archive
migration. It does not yet replace all `kwr`
commands. See [the parity ledger](docs/migration/parity.md),
[setup and rollback instructions](docs/migration/runbook.md), and
[verification evidence and remaining work](docs/migration/ledger.md).
Copy migration requires an unused destination in a quiescent directory; see the
runbook for the concurrent-writer constraint.

```sh
scripts/rust.sh fetch --locked
scripts/verify-rust.sh
# Separate localhost-only HTTP/proxy/TLS fixture gate; requires existing OpenSSL:
scripts/verify-http.sh
scripts/verify-providers.sh
./target/debug/kwr-rs plan "agentic retrieval source quality" --json
```

## Verification

```sh
scripts/verify.sh
```

Developer shortcut:

```sh
make verify
```

The verifier compiles the package, runs unit tests, and checks that common raw/runtime artifacts are not tracked.

Completion evidence is tracked in [docs/completion-audit.md](docs/completion-audit.md).

GitHub Flow and contribution expectations are documented in
[docs/github-flow.md](docs/github-flow.md) and [CONTRIBUTING.md](CONTRIBUTING.md).

## Documentation Map

- [docs/search-capability.md](docs/search-capability.md): how search quality is improved.
- [docs/research-flow.md](docs/research-flow.md): research workflow and flowchart.
- [docs/operations.md](docs/operations.md): routine operation and token-budget benchmarks.
- [docs/rl-and-evaluation.md](docs/rl-and-evaluation.md): reinforcement-learning path and reward design.
- [docs/research-quality-benchmark.md](docs/research-quality-benchmark.md): benchmark log.
- [docs/domain-validation-benchmark-plan-2026-05-28.md](docs/domain-validation-benchmark-plan-2026-05-28.md): adoption, implementation, and domain-category benchmark design.
- [docs/trusted-source-registry-2026-05-29.md](docs/trusted-source-registry-2026-05-29.md): domain-specific trusted source and bias metadata registry.
- [docs/metasearch-engine-design.md](docs/metasearch-engine-design.md): SearXNG-inspired Katala metasearch design.
- [docs/firecrawl-search-re-source-notes-2026-06-15.md](docs/firecrawl-search-re-source-notes-2026-06-15.md): Firecrawl search source analysis and Katala adaptation notes.
- [docs/metasearch-enhancement-research-2026-05-27.md](docs/metasearch-enhancement-research-2026-05-27.md): next OSS techniques to strengthen metasearch.
- [docs/metasearch-implementation-plan-2026-05-27.md](docs/metasearch-implementation-plan-2026-05-27.md): implementation plan and verification boundary.
- [docs/feed-provider-implementation-plan-2026-05-28.md](docs/feed-provider-implementation-plan-2026-05-28.md): RSS/Atom/JSON Feed provider implementation plan.
- [docs/design.md](docs/design.md): architecture and contracts.
- [docs/source-evidence.md](docs/source-evidence.md): source evidence and implementation decisions.
- [docs/mcp-config-examples.md](docs/mcp-config-examples.md): MCP client configuration examples.
- [docs/github-management.md](docs/github-management.md): GitHub publication and routine operation.
- [docs/github-flow.md](docs/github-flow.md): branch, PR, verification, and merge flow.
- [docs/completion-audit.md](docs/completion-audit.md): completion evidence.

## RustXNG と Codex でローカル文書を検索する

Python 版の開発用インストール後、RustXNG の clean プロファイルと構築済みの
ローカル索引を用意します。以下は索引が index-docs にある場合の例です。

```sh
rustxng --profile clean --bind 127.0.0.1 --port 29483
```

別のターミナルで検索し、同じ Python 環境を Codex に登録します。

```sh
python3 -m katala_web_research.rustxng 'git rebase 使い方'
codex mcp add katala_local -- "$(command -v python3)" -m katala_web_research.rustxng --stdio
```

新しいセッションで「katala_search で Git rebase の公式資料を探して」と依頼します。
既存の kwr mcp とは独立した改行区切りの検索専用 MCP です。
ローカル文書の抜粋は信頼できないデータとして扱ってください。

- 既存の Katala DB を併用するには、両方のコマンドの末尾に
  `--archive /absolute/path/to/archive.sqlite` を追加します。検索ごとに読み取り専用接続を開閉します。
- 原文、空白区切りの ASCII 語、日英技術語辞書による展開を使い、
  各上位5件を RRF で統合します。辞書は限定的で、一般翻訳は行いません。
- ローカルの2ソースに共通する候補がない場合のみ、任意の
  `--external-port 29484` で別の RustXNG に原文を送信できます。
  この設定では外部の検索事業者へ検索語が送信されます。機密情報には使用しないでください。
  既定では外部へのフォールバックは無効です。
- 障害時は warnings、外部検索を試したかどうかは external_attempted で確認できます。

<details>
<summary>日本語の技術検索</summary>

日本語の助詞と接した識別子や複合語から検索候補を作ります。例えば
「Gitで変更を一時退避する」は `stash`、「Cargoのワークスペース」は
`workspaces` で追加検索します。ネットワーク翻訳やモデルは不要です。
原文も残し、展開後の重複を除いて最大3回ローカル検索します。

`--archive` が設定されていると、収録済みの公式文書の見出しとURLも照合し、
全文の順位統合に加点します。製品名・識別子・日本語の複合語が手がかりです。
略語や複数製品を含む質問では製品の推定を誤る場合があります。
同一アーカイブ内の見出しと本文を外部検索の判定で別ソースとして数えません。

</details>

<details>
<summary>ローカルの多言語ベクトル検索（任意）</summary>

[多言語 E5 small の固定版](https://huggingface.co/intfloat/multilingual-e5-small/tree/614241f622f53c4eeff9890bdc4f31cfecc418b3)
から `tokenizer.json` と `onnx/model_qint8_avx512_vnni.onnx` を取得して、
信頼できるローカルディレクトリの直下に両方を置きます。モデルと索引は別途用意します。

```sh
python -m pip install -e '.[semantic]'
export KWR_E5_DIR=/absolute/path/to/e5
python -m katala_web_research.dense /absolute/path/to/archive.sqlite "$KWR_E5_DIR"
```

同じ環境変数と `--archive` を検索プロセスにも指定します。製品が推定できたとき、
タイトル・URL末尾・本文冒頭の最大72トークンから作ったベクトルと質問の類似度により
最大24候補を追加し、全文・見出し・識別子の結果とまとめて再順位付けします。
既定の31係数は同梱しています。`KWR_E5_DIR/weights.json` に同じ順序の数値配列を置くと
上書きできます。文書の更新後は索引を再構築して検索プロセスを再起動してください。
索引は本文由来のデータを含みます。アーカイブと同様に管理してください。

</details>

<details>
<summary>公式コマンドの説明と多言語 Cross-Encoder（任意）</summary>

上の E5 索引を作った後、同じアーカイブを指定します。Git・Cargo・Docker の公式マニュアルが
収録されている場合に説明を抽出し、コマンド名・説明・日本語の別表現で検索できるようにします。
2本目のコマンドは文書索引を変更せず commands.npz を追加します。元に戻すには commands.json と commands.npz を
検索用ディレクトリから退避し、検索プロセスを再起動してください。

```sh
python -m katala_web_research.cli_index /absolute/path/to/archive.sqlite "$KWR_E5_DIR"
python -m katala_web_research.command_vectors "$KWR_E5_DIR"
```

[多言語 mMARCO MiniLM の固定版](https://huggingface.co/cross-encoder/mmarco-mMiniLMv2-L12-H384-v1/tree/1427fd652930e4ba29e8149678df786c240d8825)
の tokenizer.json と onnx/model_qint8_arm64.onnx を同じディレクトリの直下に置き、
その絶対パスを KWR_CROSS_DIR に指定して検索プロセスを再起動します。
Apple Silicon で検証しました。E5で候補が得られた検索について、上位のスコア差に応じて
通常は最大2、4、7件、不一致が大きいときは最大10件を選び、質問と文書を合わせて48トークン以内で評価します。
この変数を未設定にすると再評価を省略します。モデルの読み込みに失敗した場合は
警告付きで元の順位を返します。各モデルはローカルCPUで動作します。

</details>

<details>
<summary>セクション検索と条件付き再ランキング</summary>

E5 のページ索引と同じスナップショットから、次のコマンドでセクション索引を追加できます。

```bash
python -m katala_web_research.sections /absolute/path/to/archive.sqlite "$KWR_E5_DIR"
```

見出しが残っていればその位置を優先します。平文では短い見出し候補や文・改行の境界を使います。
1ページ最大8区間を先頭から末尾まで分散して選び、タイトルと各区間の冒頭を合わせて最大56トークンで
ベクトル化します。全節の全文を埋め込む方式ではありません。検索時は対象製品内で最も近い区間を
URLごとに1件選び、最大16ページを候補に加えます。該当箇所は本文の文字位置
`section_start` 以上、`section_end` 未満で、抜粋は最大480文字です。
本文を更新した場合はURLが同じでも両索引を再構築し、プロセスを再起動してください。
`KWR_SECTIONS=0` でセクション検索を停止できます。

対象製品内の上位2件の点差を使い、対象製品外の候補が首位なら全体の首位と製品内首位の差を使います。
製品内に1件しかなくその候補が首位なら得点自体を使います。通常は1.25未満で再評価します。
文書ベクトル、区間、用語、識別子、CLI、RustXNG のうち2方式以上かつ投票の半数以上が
製品内の暫定首位と異なる場合、操作対象が確定していなければ判定の閾値を3.5に広げます。
その場合、先頭6件に各方式の推薦を優先して最大10件まで加え、モデル出力の差が小さいときは加点を抑えます。
`KWR_CONSENSUS=0` で不一致による拡大を無効化できます。
これは首位が逆転し得るかを基準にした近似で、正答確率ではありません。
再評価前の対象製品内の首位に `cross_decision` と `score_gap` を記録します。
比較用に `KWR_CROSS_MODE=always` を指定すれば、点差による省略を解除できます。

</details>

<details>
<summary>日本語の本文索引とCLIの操作意図</summary>

ページ・セクション索引と同じアーカイブから用語索引を追加します。

```bash
python -m katala_web_research.evidence /absolute/path/to/archive.sqlite "$KWR_E5_DIR"
```

タイトルと各ページの先頭16,000文字から漢字・カタカナの部分語と英数字の識別子を抽出し、
製品別の出現文書数と表題・冒頭・本文の一致度を使います。原文の語を翻訳語より優先します。
ページ候補を36件、CLIベクトル候補を12件に広げ、用語索引から最大16件を追加します。
アーカイブ更新時は他の索引と同時に再構築してください。索引がない場合も検索できます。
比較時は KWR_TERMS=0 で用語検索全体、KWR_TERM_BOOST=0 でその追加加点だけを無効にできます。

参照や一覧を求める検索では、Docker・Git・Cargoの削除や停止に関係する一部の公式CLIページを
候補から除き、Dockerでは操作の対象と動詞に合うページを優先します。明示的な削除依頼は対象外です。
語句による推定には限界があり、コマンドの実行可否を判断する機能はありません。

</details>

<details>
<summary>正解ラベルを使う追加索引</summary>

検証用に取り分けた質問と重ならない開発用データを指定します。入力は各要素に
`query`（質問文）と `gold`（正解URLの配列）を持つJSON配列です。

```bash
python -m katala_web_research.prototypes development.json "$KWR_E5_DIR"
```

同じURLに対応する質問のE5ベクトルと、ページ別の平均ベクトルを保存します。
検索時は同じ製品内で平均を引いたコサイン類似度を求め、最大10ページを候補に追加します。
新しい索引では平均との類似度45%と最も近い用例との類似度55%を使います。旧索引では平均のみを使います。
アーカイブ中に存在するURLだけが対象です。正解ラベルの偏りは順位に影響します。
データはローカルで管理し、評価中は更新しないでください。KWR_PROTOTYPES=0 で無効化できます。

</details>

<details>
<summary>正例・負例の比較による順位付け</summary>

E5の候補が得られたときは、複数候補の従来スコアとペア比較モデルの値を合わせてから、
操作意図とCross-Encoderによる調整を行います。句ごとに操作の対象、否定、実行済みの状態を区別します。
複数の動作を一文に含む場合には否定の範囲を誤ることがあります。
`KWR_PAIRWISE=0` でペア比較だけを無効にできます。

同梱の data/pairwise.json は開発用1,000問中、候補に正解と不正解が両方あった997問から学習した係数です。
同じ質問の候補だけを比較し、上位の誤答とその下の誤答の一部を使います。
学習用の入力は1行ごとに [ラベル, 候補配列] を持つJSONLです。ラベルに query と gold を含め、
候補にはペア比較前の SearchResult.to_dict() を指定します。評価用データとは分けてください。
再学習には NumPy を使い、推論時の追加依存はありません。

```bash
python -m katala_web_research.pairwise train.jsonl candidate-weights.json
```

</details>

## License

[MIT](LICENSE)
