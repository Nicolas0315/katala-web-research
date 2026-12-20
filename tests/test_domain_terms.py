import unittest

from katala_web_research.domain_terms import domain_terms


class DomainTermsTest(unittest.TestCase):
    def test_git_explicit_command_takes_priority(self):
        self.assertEqual(domain_terms("Git log でマージコミットを見つける")[0], "log")
        self.assertEqual(domain_terms("Ｇｉｔ　ｂｒａｎｃｈ の削除")[0], "branch")

    def test_git_intent(self):
        for query, command in (
            ("Gitの作業を退避", "stash"),
            ("Gitで直前のコミットメッセージを書き直す", "commit"),
            ("Gitのコミットを履歴を残して打ち消す", "revert"),
            ("Gitのコミットごとに二分探索", "bisect"),
            ("Gitで一部のコミットだけ適用", "cherry-pick"),
            ("Gitでブランチを切り替えたい", "switch"),
        ):
            with self.subTest(query=query):
                self.assertEqual(domain_terms(query)[0], command)

    def test_cargo_vs_rust(self):
        self.assertEqual(domain_terms("Rustのcargoで依存関係を追加")[0], "specifying-dependencies")
        self.assertEqual(domain_terms("Cargo.toml に workspace の指定")[0], "workspaces")
        self.assertEqual(domain_terms("cargo build --release の最適化")[0], "profiles")
        self.assertEqual(domain_terms("Rust build.rsを使う")[0], "build-scripts")
        self.assertEqual(domain_terms("cargo test --doc")[0], "test")

    def test_rust_topics(self):
        for query, term in (
            ("Rust 非同期処理", "async"),
            ("Rust 同期処理", "concurrency"),
            ("Rustで借用", "borrowing"),
            ("Rust HashMapのentry", "hash maps"),
            ("Rustのライフタイム", "lifetimes"),
            ("Rust 配列を繰り返すイテレータ", "iterators"),
        ):
            with self.subTest(query=query):
                self.assertEqual(domain_terms(query)[0], term)

    def test_others(self):
        for query in (
            "GitHub Actionsの環境変数",
            "trust management",
            "digital marketing",
            "Pythonで辞書を作る",
            "cargoes",
            "",
        ):
            self.assertEqual(domain_terms(query), [])

    def test_intent_order(self):
        for query, term in (
            ("Gitで各行を書いた人を調べる", "blame"),
            ("GitでHEADの移動履歴を確認", "reflog"),
            ("Gitで追跡していないファイルを削除", "clean"),
            ("Gitで一部分だけステージする", "add"),
            ("DockerのCPU使用率を制限", "resource constraints"),
            ("Docker Composeでサービスの起動順を制御", "startup order"),
            ("Dockerでイメージを複数のアーキテクチャ用にビルド", "multi platform"),
            ("Dockerでポートを公開", "port publishing"),
            ("Rust Tokioの非同期処理を同期関数から実行", "bridging"),
            ("Tokioの送信側でmpscを使う", "channels"),
            ("Tokioで非同期の処理を安全に終了", "shutdown"),
            ("Rustのジェネリックな構造体", "generics"),
            ("Rustで内部可変性を使いたい", "interior mutability"),
            ("Reactで外部ストアを購読", "usesyncexternalstore"),
            ("Reactでstateの配列を変更する", "updating arrays"),
            ("ReactのuseRefで測定", "useref"),
        ):
            with self.subTest(query=query):
                self.assertEqual(domain_terms(query)[:1], [term])

    def test_command_families(self):
        for query, command in (
            ("Gitで直近のタグをもとにバージョンを表示", "describe"),
            ("Gitで貢献を著者ごとに数える", "shortlog"),
            ("Gitでスクリプト用にporcelain形式で状態を出力", "status"),
            ("Gitでメール用のパッチを出力", "format-patch"),
            ("Gitでリポジトリの整合性を検査", "fsck"),
            ("Cargoの依存ツリーを表示", "cargo-tree"),
            ("Cargo.lockを更新", "cargo-update"),
            ("Cargoでライブラリの文書を生成", "cargo-doc"),
            ("Cargoでビルド成果物を消したい", "cargo-clean"),
            ("Cargoでツールをインストール", "cargo-install"),
            ("Dockerでホストからコンテナにファイルをコピー", "cp"),
            ("Dockerでレジストリにログイン", "login"),
            ("Dockerでイメージのtarを読み込む", "load"),
            ("Reactで開発ツールにフックの値を表示", "usedebugvalue"),
            ("Reactでサーバーが生成したHTMLを再利用", "hydrateroot"),
            ("Reactで兄弟のstateを引き上げたい", "sharing state"),
        ):
            with self.subTest(query=query):
                self.assertEqual(domain_terms(query)[:1], [command])

    def test_specialized_operations(self):
        for query, term in (
            ("Gitでファイルを移す", "mv"),
            ("Gitでネットワークなしで履歴を配布", "bundle"),
            ("Gitでリポジトリのルートを確認", "rev-parse"),
            ("Cargoでパッケージ情報をJSONで出す", "cargo-metadata"),
            ("Cargoでベンチマークを実行", "cargo-bench"),
            ("Rustの定数宣言", "variables and mutability"),
            ("Rustで変数に代入すると元の値が使えない", "ownership"),
            ("Tokioのmainマクロ", "hello tokio"),
            ("Reactで要素を複製", "cloneelement"),
            ("Docker Composeでボリュームもまとめて削除", "down"),
            ("Dockerでコンテナ一覧", "ls"),
        ):
            with self.subTest(query=query):
                self.assertEqual(domain_terms(query)[:1], [term])
