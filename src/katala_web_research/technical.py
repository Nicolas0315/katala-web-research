"""Offline, product-scoped Japanese technical terminology for English retrieval."""

import re
import unicodedata

# Each tuple requires all its cues, in any order. Return searchable API names,
# flags and concepts, never document URLs. Keep compound operations together.
_RULES: dict[str, list[tuple[str, ...]]] = {
    "python": [
        ("zip", "長さ|異な|揃|厳密", "functions zip strict"),
        ("右|末尾|後ろ", "区切|分割", "stdtypes rsplit"),
        ("時差|タイムゾーン", "datetime astimezone"),
        ("日時|日付", "datetime"),
        ("非同期|asyncio", "超過|制限|期限|タイムアウト", "asyncio-task timeout wait_for"),
        ("標準エラー|stderr", "向け|変更|捕捉|リダイレクト", "contextlib redirect_stderr"),
        ("標準出力|stdout", "向け|変更|捕捉|リダイレクト", "contextlib redirect_stdout"),
        ("文字列|リスト", "組み込み型|スライス|部分文字列|大文字|小文字|空白|先頭|末尾", "stdtypes"),
        ("組み込み関数|組込み関数", "functions"),
        ("例外", "連鎖|基底|階層", "exceptions"),
    ],
    "cargo": [
        ("機能|フィーチャ", "依存|有効|無効", "features"),
        ("並列|ジョブ", "build jobs"),
    ],
    "rust": [
        ("寿命|ライフタイム", "lifetime syntax"),
        ("ジェネリック|総称型", "具体|単相|型ごと", "generics monomorphization"),
        ("公開|可視性|pub", "モジュール|列挙|構造体", "paths visibility"),
        ("単一|一つ|使わず", "コンパイル", "hello world rustc"),
    ],
    "git": [
        ("改名|名前変更|リネーム", "履歴|さかのぼ", "log follow"),
        ("親|メインライン", "取り込|適用", "cherry-pick mainline"),
        ("自動退避|自動的に退避", "リモート|pull", "pull autostash"),
    ],
    "docker": [
        ("compose", "正常|健全|ヘルス", "待|起動", "up wait"),
        ("環境変数", "ファイル", "起動", "run env-file"),
        ("終了コード", "探|絞|一覧", "ls filter exited"),
    ],
    "react": [
        ("更新関数|更新キュー|バッチ処理", "queueing state updates"),
        ("props", "比較", "memo"),
        ("エフェクト|副作用", "二度|二回|2回|再実行", "useeffect"),
        ("key", "子|一意|リスト", "rendering lists"),
    ],
    "fastapi": [
        ("ルーター|apirouter", "bigger applications include_router"),
        ("説明|ドキュメント文字列", "ルート|関数|操作", "path operation configuration"),
        ("配列|入れ子|ネスト", "json|モデル|リクエスト", "body nested models"),
    ],
    "kubernetes": [
        ("同じpod|同一のpod", "通信|クライアント", "service session affinity"),
        ("uid|一意", "名前|識別", "names uid"),
    ],
    "javascript": [
        ("位置|添字|インデックス", "最後|末尾から", "同じ|値|一致", "lastindexof"),
        ("並び順|ロケール|辞書順", "文字列|比較", "localecompare"),
        ("埋め|揃え", "右|末尾", "padend"),
        ("埋め|揃え", "左|先頭", "padstart"),
        ("小数", "ゼロ|0に向|整数部分", "trunc"),
        ("直前|手前", "子|ノード", "追加|挿入", "insertbefore"),
        ("セレクタ", "合う|一致するか|マッチするか", "matches"),
    ],
    "nginx": [
        ("バックエンド|転送先", "障害|失敗|負荷分散", "upstream max_fails"),
        ("変数", "組み合|応じ|別の変数", "map"),
        ("バックエンド|プロキシ", "location|書き直", "proxy proxy_redirect"),
    ],
    "numpy": [
        ("正定値|コレスキー", "linalg.cholesky"),
        ("同じ|合わせ", "形|型", "ゼロ|0で", "zeros_like"),
        ("一定|等間隔", "刻み|幅|ステップ", "arange"),
    ],
    "tokio": [("バッファ", "読み込|書き込", "io")],
}
_PATTERN = {
    key: [(tuple(re.compile(cue) for cue in row[:-1]), row[-1]) for row in rows] for key, rows in _RULES.items()
}
_ALIASES = {"k8s": "kubernetes", "mdn": "javascript", "ブラウザ": "javascript"}


def terms(key: str, query: str) -> list[str]:
    text = unicodedata.normalize("NFKC", query).lower()
    for cues, english in _PATTERN.get(_ALIASES.get(key, key), []):
        if all(cue.search(text) for cue in cues):
            return english.split()
    return []
