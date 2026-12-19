"""Ordered bilingual retrieval hints. No network, command execution or per-page mappings."""

import re
import unicodedata

# Japanese particles often touch English identifiers. An ASCII boundary works
# here whereas Python's default Unicode word boundary misses "Gitで".
_GIT_COMMANDS = frozenset(
    "add am apply archive bisect blame branch bundle cat-file check-ignore checkout cherry "
    "cherry-pick clean clone commit config describe diff difftool fetch filter-branch format-patch "
    "fsck gc grep help init log ls-files ls-remote merge mergetool mv notes pull push range-diff "
    "rebase reflog remote repack rerere reset restore revert rev-parse rm shortlog show sparse-checkout "
    "squash stash status submodule switch tag update-index whatchanged worktree".split()
)

# Put specific intents before general nouns such as branch, commit, or file.
_GIT = (
    ("cherry-pick", "チェリーピック|特定の?コミット|一部の?コミット|コミットだけ"),
    ("bisect", "二分探索|二分検索|バグの原因|不具合.*導入"),
    ("stash", "スタッシュ|退避|一時保存|作業.*一時"),
    ("reflog", "リフログ|参照ログ|消えたコミット|削除.*復旧|復元.*ブランチ"),
    ("worktree", "ワークツリー|作業ツリー.*追加|複数.*作業ディレクトリ"),
    ("submodule", "サブモジュール"),
    ("blame", "行ごと|行単位|誰が|最終更新者|行の履歴"),
    ("rebase", "リベース|コミット.*まとめ|履歴.*書き換|履歴.*整理"),
    ("revert", "リバート|打ち消|取消しコミット|取り消.*コミット|履歴.*残し"),
    ("reset", "リセット|コミット.*取り消|コミット.*戻|ステージ.*解除"),
    ("restore", "リストア|変更.*破棄|ファイル.*復元|ファイル.*戻"),
    ("diff", "差分|変更点|比較"),
    ("log", "変更履歴|コミット履歴|履歴.*表示|履歴.*絞"),
    ("show", "コミット.*内容|コミット.*詳細"),
    ("commit", "コミットメッセージ|直前.*修正|コミット.*修正"),
    ("config", "設定|ユーザー名|メールアドレス|エイリアス"),
    ("switch", "切り替|切替"),
    ("clone", "クローン|複製"),
    ("fetch", "フェッチ|取り込まず"),
    ("push", "プッシュ|送信|リモート.*削除"),
    ("pull", "プル|最新.*取り込"),
    ("tag", "タグ"),
    ("merge", "マージ|統合|競合|コンフリクト"),
    ("clean", "未追跡.*削除|追跡.*ない.*消"),
    ("rm", "追跡.*外|追跡.*やめ"),
    ("ignore", "無視|除外|gitignore"),
    ("add", "ステージング|ステージに|部分的.*追加"),
    ("branch", "ブランチ"),
    ("remote", "リモート"),
    ("status", "作業状態|状態.*確認"),
    ("init", "初期化"),
    ("grep", "検索"),
    ("commit", "コミット"),
)

_CARGO = (
    ("workspaces", r"ワークスペース|作業空間|\bworkspaces?\b"),
    ("build-scripts", r"ビルドスクリプト|build\.rs|rerun-if"),
    ("features", r"フィーチャ|機能フラグ|\bfeatures?\b|オプション.*依存|依存.*オプション"),
    ("profiles", "プロファイル|最適化|opt-level|--release"),
    ("environment-variables", "環境変数"),
    ("build-cache", "キャッシュ"),
    ("config", r"設定|構成|config\.toml|\bconfig\b"),
    ("overriding-dependencies", "上書き|パッチ|patch"),
    ("resolver", r"依存.*解決|resolver|cargo\.lock"),
    ("specifying-dependencies", "依存|dependencies|dependency"),
    ("publishing", r"公開|publish|crates\.io"),
    ("registries", r"レジストリ|registr(y|ies)"),
    ("semver", "互換|セマンティック|semver"),
    ("cargo-targets", "ターゲット|targets"),
    ("manifest", r"マニフェスト|cargo\.toml"),
)

_RUST = (
    ("methods", "メソッド"),
    ("hash maps", r"ハッシュマップ|連想配列|\bhashmap\b"),
    ("iterators", r"イテレータ|\b(iter|iterator|collect)\b"),
    ("closures", r"クロージャ|無名関数|\bclosure\b"),
    ("lifetimes", r"ライフタイム|生存期間|\blifetime\b"),
    ("borrowing", r"借用|借り|\bborrow\b"),
    ("ownership", r"所有権|ムーブ|\bmove\b"),
    ("references", "参照渡し|可変参照"),
    ("slices", r"スライス|\bslice\b"),
    ("match", r"パターンマッチ|\bmatch\b"),
    ("enums", r"列挙|\benum\b"),
    ("traits", r"トレイト|\btrait\b"),
    ("generics", "ジェネリ|総称型|型引数|generic"),
    ("structs", r"構造体|\bstruct\b"),
    ("mutability", r"可変|変更可能|シャドー|\bmut\b"),
    ("variables", "変数|シャドー"),
    ("recoverable errors", r"伝播|伝搬|\bresult\b"),
    ("panic", "パニック|panic"),
    ("error handling", "エラー|例外"),
    ("reference counted", r"参照カウント|\brc\b"),
    ("smart pointers", r"スマートポインタ|\b(box|rc|arc|deref|drop)\b"),
    ("message passing", r"チャネル|チャンネル|メッセージ|\bmpsc\b"),
    ("shared state", r"共有状態|排他|\b(mutex|arc)\b"),
    ("threads", "スレッド|thread"),
    ("concurrency", "並行|並列|(?<!非)同期処理"),
    ("async", "非同期|await|async"),
    ("running tests", "テスト.*実行|テスト.*絞|テスト.*並列"),
    ("tests", r"テスト|\btest\b"),
    ("macros", "マクロ|macro"),
    ("unsafe", "安全でない|unsafe"),
    ("vectors", r"ベクタ|動的配列|\bvec\b"),
    ("strings", r"文字列|\b(string|str)\b"),
    ("modules", r"モジュール|\bmod\b"),
    ("functions", r"関数|\bfn\b"),
    ("data types", "データ型|配列|タプル|整数型"),
    ("control flow", "ループ|繰り返し|条件分岐"),
    ("installation", "インストール|導入"),
)


def domain_terms(query: str) -> list[str]:
    """Return up to four distinct concepts, strongest first."""
    text = unicodedata.normalize("NFKC", query).lower()
    words = re.findall(r"[a-z][a-z0-9_-]*", text)
    rules: tuple[tuple[str, str], ...]
    if "git" in words or ".gitignore" in text:
        rules = _GIT
        command = re.search(r"\bgit\s+([a-z-]+)", text, re.ASCII)
        explicit = [command[1]] if command and command[1] in _GIT_COMMANDS else []
        if not explicit:
            explicit = [w for w in words if w in _GIT_COMMANDS]
    elif "cargo" in words or "build.rs" in text:
        rules = _CARGO
        explicit = []
    elif "rust" in words or "rustlang" in words:
        rules = _RUST
        explicit = []
    else:
        return []
    terms = [term for term, pattern in rules if re.search(pattern, text, re.ASCII)]
    if rules is _CARGO and not terms:
        terms = [
            w
            for w in words
            if w in {"test", "build", "publish", "run", "check", "install", "doc", "tree", "update", "add", "new"}
        ]
    return list(dict.fromkeys(explicit + terms))[:4]
