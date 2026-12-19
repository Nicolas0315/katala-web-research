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
