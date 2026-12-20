"""Build a local command-description index from archived official manuals."""

import json
import re
import unicodedata
from contextlib import closing
from functools import lru_cache
from pathlib import Path

from .archive import Archive
from .domain_terms import domain_terms
from .models import SearchResult
from .operations import docker_target

_PREFIXES = {
    "docker": "https://docs.docker.com/reference/cli/docker/",
    "git": "https://git-scm.com/docs/git-",
    "cargo": "https://doc.rust-lang.org/cargo/commands/cargo-",
}
# Operation phrases are independent of source URLs and English manual text.
_ALIASES = {
    "cargo bench": "ベンチマーク 性能測定 性能を測",
    "cargo clippy": "リンター リント 静的解析",
    "cargo fix": "自動適用 自動で修正 コンパイラの提案 警告を直 エディション移行",
    "cargo fmt": "フォーマット 整形する コード整形",
    "cargo info": "クレートの詳細 パッケージの情報",
    "cargo init": "既存のディレクトリ 既存フォルダ",
    "cargo locate-project": "マニフェストの場所 プロジェクトの場所 マニフェストのパス",
    "cargo login": "認証トークン ログイン",
    "cargo logout": "ログアウト",
    "cargo pkgid": "パッケージid パッケージ識別子",
    "cargo search": "クレートを探 クレートを検索 パッケージを検索",
    "cargo uninstall": "アンインストール インストールしたバイナリを削除",
    "cargo rustc": "コンパイラに引数 rustcに",
    "git init": "空のリポジトリ 初期ブランチ 初期化 新しいリポジトリ",
    "git pull": "早送り リモートの更新 最新の変更を取り込",
    "git push": "強制プッシュ 追跡先を設定 リモートに送 リモートのブランチを削除",
    "git clone": "浅い 複製 クローン 深さを指定",
    "git archive": "アーカイブ zip形式 tar形式",
    "git grep": "追跡ファイル内 文字列を検索 正規表現",
    "git reset": "コミットを取り消 変更を残 直前の状態 ステージから戻",
    "git merge": "マージを中止 マージコミット 早送りせず",
    "git mergetool": "マージツール 外部ツールで解決",
    "git describe": "最寄りのタグ タグから バージョン名",
    "git rerere": "解決を記録 競合の解決 再利用",
    "git gc": "不要なオブジェクト ガベージ 領域を回収",
    "git fsck": "破損 整合性 到達不能",
    "git apply": "パッチを適用 適用できるか",
    "git am": "メールから メールのパッチ",
    "git shortlog": "貢献者 作者別 著者ごと",
    "git ls-remote": "リモートの参照 リモートのタグ",
    "git ls-tree": "ツリーの中身 ツリーの内容",
    "git notes": "注釈を追加 メモを追加",
    "git cat-file": "オブジェクトの内容 オブジェクトのサイズ オブジェクトの種類",
    "git check-attr": "属性を確認 適用される属性",
    "git difftool": "外部の差分 外部ツールで比較",
    "docker container top": "プロセス一覧 プロセスの一覧 プロセスを表示 プロセスを確認",
    "docker container kill": "シグナルを送 強制終了",
    "docker container pause": "一時停止 凍結",
    "docker container unpause": "一時停止を解除 再開",
    "docker container wait": "終了を待 終了コード",
    "docker container restart": "再起動する 再起動したい",
    "docker container start": "停止済みのコンテナを起動 停止したコンテナを再",
    "docker container create": "起動せず 実行せずに作成",
    "docker container rename": "コンテナ名を変更 コンテナの名前",
    "docker container attach": "入出力に接続 標準出力に接続 アタッチ",
    "docker container export": "ファイルシステムを エクスポート",
    "docker volume create": "ボリュームを作成",
    "docker volume inspect": "ボリュームの詳細 マウントポイント 保存場所",
    "docker volume ls": "ボリュームを一覧 ボリュームの一覧",
    "docker volume rm": "ボリュームを削除",
    "docker volume prune": "未使用のボリューム 使われていないボリューム",
    "docker network ls": "ネットワークを一覧 ネットワークの一覧",
    "docker network prune": "未使用のネットワーク",
    "docker network rm": "ネットワークを削除",
    "docker image inspect": "イメージの詳細 イメージの情報",
    "docker image rm": "イメージを削除 タグを削除",
    "docker image prune": "未使用のイメージ タグのないイメージ",
    "docker system events": "イベントを イベントの",
    "docker system info": "システム情報 デーモンの情報",
    "docker compose exec": "起動中のサービス コマンドを実行",
    "docker compose build": "再ビルド ビルドする",
    "docker compose restart": "再起動",
    "docker compose pull": "イメージを取得 ダウンロード",
    "docker compose watch": "監視 変更を反映 自動同期",
    "docker compose ls": "プロジェクトの一覧 プロジェクトを一覧",
    "docker compose stop": "削除せず 停止だけ",
    "docker compose port": "公開ポート ホスト側のポート",
    "docker compose images": "イメージを一覧",
    "git remote": "追跡ブランチ リモート名 リモートの追加",
    "git log": "作者 日付 履歴 絞り込 コミット一覧 キーワード 期間 グラフ 表示順 変更履歴 特定のファイル",
    "git diff": "差分 変更されたファイル 変更ファイル ファイル名 名前だけ 行数 比較 ステージ済みの差分",
    "git add": "ステージング 一部分 対話的 ステージに 部分的",
    "git commit": "直前のコミット メッセージ 修正 署名 空のメッセージ",
    "git status": "作業ツリーの状態 変更状態 短い形式 状態 未追跡",
    "git blame": "各行 誰が 最後に変更 行ごと 作者",
    "git mv": "移動 移し 名前変更 改名 リネーム",
    "git rm": "追跡対象から 削除せず 追跡をやめ",
    "git rev-parse": "ルート 絶対パス ハッシュ 省略形",
    "git bundle": "ネットワークを使わず オフライン 履歴ごと 持ち運",
    "git clean": "未追跡 掃除 追跡していない 削除対象 無視対象 ビルド生成物",
    "git stash": "退避 作業を退避 一時保存 退避した",
    "git show": "詳細 コミットの内容",
    "git branch": "ブランチ一覧 ブランチを一覧 ブランチ名 ブランチの削除",
    "git tag": "タグ付け タグ一覧 タグを一覧 注釈付き",
    "git cherry-pick": "別のブランチのコミット 選んで取り込 チェリーピック",
    "git ls-files": "追跡中のファイル 管理対象のファイル 追跡対象の一覧",
    "git fetch": "リモートの変更 取り込まず 削除されたブランチ",
    "git rebase": "まとめる 並べ替え 履歴の整理 リベース",
    "git reflog": "移動履歴 消えた 過去の位置",
    "git switch": "切り替え 新しいブランチ",
    "git worktree": "複数の作業 ワークツリー 同時に作業 作業ツリーを 作業ツリーの追加 作業ツリーの削除",
    "git sparse-checkout": "一部のディレクトリ 必要なファイルだけ",
    "git bisect": "不具合 原因 二分探索",
    "git format-patch": "メール形式 パッチファイル",
    "git submodule": "サブモジュール 入れ子",
    "git config": "設定値 ユーザー名 エイリアス",
    "git check-ignore": "無視される 除外される 理由",
    "git merge-base": "共通祖先 分岐点",
    "git restore": "変更を破棄 取り消し 元に戻",
    "git revert": "打ち消 履歴を残",
    "cargo yank": "撤回 取り下げ 誤って公開 公開済み 公開したバージョン 新たに使われない",
    "cargo publish": "公開する 配布 レジストリに登録",
    "cargo package": "パッケージ化 配布物 アーカイブ 含まれるファイル",
    "cargo tree": "依存関係のツリー 依存元 重複バージョン 逆引き 逆向き 依存しているか",
    "cargo vendor": "ローカルにコピー 同梱 ベンダー",
    "cargo metadata": "構成情報 メタデータ 機械可読",
    "cargo fetch": "事前に オフライン 依存先をダウンロード",
    "cargo generate-lockfile": "ロックファイルだけ ロックファイルを生成 ロックファイルを作",
    "cargo check": "生成せず コンパイルエラー 型チェック",
    "cargo update": "更新 バージョンを固定",
    "cargo add": "依存関係を追加 依存先を追加 開発用として追加",
    "cargo remove": "依存関係を削除 依存を外",
    "cargo clean": "成果物 生成物 掃除",
    "cargo run": "実行する サンプルを実行 バイナリを指定",
    "cargo build": "リリースビルド ビルドする クロスコンパイル",
    "cargo test": "テストを実行 特定のテスト",
    "cargo doc": "ドキュメントを生成 文書を開",
    "cargo install": "インストール済み 一覧表示",
    "cargo owner": "所有者 オーナー",
    "cargo new": "ひな形 雛形 新しいプロジェクト",
    "docker network connect": "ネットワークに接続 ネットワークにも接続 ネットワークを追加 接続したい",
    "docker network disconnect": "切断 ネットワークから ネットワークを外",
    "docker network create": "ネットワークを作成 サブネット",
    "docker network inspect": "接続しているコンテナ ネットワークの詳細",
    "docker container run": "自動的に削除 自動削除 終了時に削除 使い捨て バックグラウンドで実行 対話モード 起動時に指定",
    "docker container diff": "追加や変更 変更されたファイル ファイルの変更 起動後 変更点 ファイルシステムの差分",
    "docker container exec": "実行中のコンテナ内 コマンドを実行 シェルに入",
    "docker container cp": "コピー 取り出したい ファイルを転送",
    "docker container ls": "コンテナを一覧 停止済みも 一覧表示 実行中のコンテナ一覧",
    "docker container logs": "ログを表示 ログを追 末尾 ログを確認",
    "docker container stats": "使用率 使用量 リアルタイム",
    "docker container stop": "猶予時間 停止する 停止したい",
    "docker container port": "ポートの対応 ポート番号を確認 ポートが ホストの何番 公開先",
    "docker container update": "制限を変更 上限を変更",
    "docker container rm": "強制削除 コンテナを削除",
    "docker container prune": "停止中のコンテナ 停止済みのコンテナを削除 削除対象",
    "docker container inspect": "アドレスを調べ 詳細情報",
    "docker container commit": "イメージに保存 イメージ化",
    "docker image save": "イメージを保存 書き出したい",
    "docker image load": "復元したい イメージを読み込",
    "docker image ls": "イメージ一覧 イメージを一覧",
    "docker image tag": "別名 タグを付け",
    "docker image pull": "イメージを取得 ダウンロード",
    "docker image push": "イメージを送信 アップロード レジストリに送",
    "docker image history": "レイヤーの履歴 イメージの履歴 各レイヤー 作成コマンド レイヤーのサイズ",
    "docker system df": "ディスク使用量 容量を確認 ディスク容量 占める 使用容量",
    "docker system prune": "一括削除 不要なデータ まとめて削除",
    "docker compose up": "起動時 起動する 起動したい 数を増や バックグラウンドで起動",
    "docker compose down": "片付け ボリュームも 停止して削除 削除したい",
    "docker compose config": "設定を確認 マージされた 変数展開後 構成を表示",
    "docker compose logs": "ログを表示 ログを追",
    "docker compose run": "一度だけ 単発",
    "docker compose scale": "台数 レプリカ数 スケール",
    "docker compose ps": "状態を確認 稼働状態 一覧表示",
    "docker login": "ログイン 標準入力",
    "docker buildx build": "複数のプラットフォーム ビルダーで",
}


def description(tool: str, body: str) -> str:
    if tool == "docker":
        m = re.search(r"^short:[ \t]*(.*(?:\n[ \t]+.+)*)", body, re.M)
        text = m[1].lstrip("|>- ") if m else ""
    else:
        m = re.search(r"\bNAME\s+\S+\s+[-—]\s+(.+?)\s+(?:SYNOPSIS|DESCRIPTION)", body, re.S)
        text = m[1] if m else body.partition("DESCRIPTION")[2].strip().split(". ")[0]
    return " ".join(text.split()).strip("'\"")[:400]


def build(db: Archive, directory: Path) -> int:
    rows = []
    for tool, prefix in _PREFIXES.items():
        for url, body in db.conn.execute(
            "SELECT url,content FROM pages WHERE url LIKE ? ORDER BY url", (prefix + "%",)
        ):
            suffix = url.removeprefix(prefix).removesuffix(".html").strip("/")
            if not re.fullmatch("[a-z0-9/-]+", suffix):
                continue
            command = tool + " " + suffix.replace("/", " ")
            text = description(tool, body)
            if text:
                rows.append(dict(url=url, command=command, description=text, aliases=_ALIASES.get(command, "").split()))
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "commands.json"
    path.write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    return len(rows)


if __name__ == "__main__":
    import sys

    with closing(Archive(Path(sys.argv[1]), read_only=True)) as db:
        print(build(db, Path(sys.argv[2])))


@lru_cache(maxsize=3)
def _entries(path: Path, stamp: int, tool: str) -> list[dict]:
    return [row for row in json.loads(path.read_text(encoding="utf-8")) if row["command"].startswith(tool + " ")]


def find(db: Archive, query: str, directory: Path) -> list[SearchResult]:
    text = unicodedata.normalize("NFKC", query).lower()
    m = re.search(r"\b(docker|git|cargo)\b", text, re.ASCII)
    path = directory / "commands.json"
    if not m or not path.is_file():
        return []
    tool = m[1]
    words = set(re.findall("[a-z0-9-]+", text))
    tail = text[m.end() :].strip()
    inferred = domain_terms(query)
    terms = [w.removeprefix("cargo-") for w in inferred]
    compose = "compose" in words or "コンポーズ" in text
    nouns = {
        "container": "コンテナ",
        "network": "ネットワーク",
        "image": "イメージ",
        "volume": "ボリューム",
        "context": "コンテキスト",
        "service": "サービス",
        "system": "システム",
        "node": "ノード",
    }
    target = docker_target(query).replace("/", " ")
    candidates = []
    for row in _entries(path, path.stat().st_mtime_ns, tool):
        cmd = row["command"]
        _, args = cmd.split(" ", 1)
        section, _, leaf = args.rpartition(" ")
        if tool == "docker" and (section == "compose") != compose:
            continue
        aliases = [a for a in row["aliases"] if a in text]
        score = 0.0
        if aliases:
            score = min(0.96, 0.5 + 0.055 * max(map(len, aliases)) + 0.18 * (len(aliases) - 1))
        if leaf in terms:
            score = max(score, 0.68 - 0.13 * terms.index(leaf))
        if args in terms and section:
            score = max(score, 0.8)
        if re.match(re.escape(args) + r"\b", tail, re.ASCII):
            score = 1.0
        elif leaf in words:
            score = max(score, 0.78)
        if tool == "docker" and args == target:
            score = 1.0
        if not score:
            continue
        if section in nouns:
            if nouns[section] in text or section in words:
                score += 0.12
            elif section != "system" and not aliases:
                score -= 0.25
        elif section and section != "compose" and section not in text:
            score -= 0.35
        if tool == "docker" and not section and ("docker container " + leaf) in _ALIASES:
            score -= 0.22
        if score > 0.22:
            candidates.append((min(1.0, score), row))
    hits: list[SearchResult] = []
    for score, row in sorted(candidates, key=lambda r: -r[0]):
        url = row["url"]
        if (
            not url.startswith(_PREFIXES[tool])
            or not db.conn.execute("SELECT 1 FROM pages WHERE url=?", (url,)).fetchone()
        ):
            continue
        hits.append(
            SearchResult(
                title=row["command"],
                url=url,
                snippet=row["description"],
                source="cli",
                rank=len(hits) + 1,
                metadata={"cli_score": round(score, 3)},
            )
        )
        if len(hits) == 8:
            break
    return hits
