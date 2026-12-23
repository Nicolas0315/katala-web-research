"""Map specific goal phrases to Docker documentation branches and actions."""

import re

BRANCHES = {
    "dhi": "強化(?:した|された|版の)?イメージ|堅牢化.*イメージ",
    "model": "推論モデル|言語モデル|モデル.*推論",
    "mcp": "外部ツール.*(?:接続|サーバー|ゲートウェイ|連携)|ツール.*ゲートウェイ",
    "sbx": "隔離(?:された)?(?:作業|開発|実行)?環境|サンドボックス",
    "scout": "イメージ.*脆弱性|脆弱性.*イメージ",
    "desktop": "デスクトップ版",
}
ACTIONS = {
    "logs": "ログ|構築記録|ビルド記録",
    "list": "列挙|一覧|まとめて見",
    "connect": "つなぎ|接続したい",
    "run": "対話実行|モデルを実行",
    "get": "設定.*詳細",
    "unload": "メモリから.*(?:降ろ|解放)",
}


def docker_family(query):
    if re.search("ではなく|以外の|せず|しない", query):
        return ""
    names = [key for key, pattern in BRANCHES.items() if re.search(pattern, query)]
    return names[0] if len(names) == 1 else ""


def path_bonus(query, rows):
    branch = docker_family(query)
    if not branch:
        return [0.0] * len(rows)
    verbs = [v for v, pattern in ACTIONS.items() if re.search(pattern, query)]
    scores = []
    for row in rows:
        parts = row["url"].rstrip("/").split("/")
        verb = "list" if parts[-1] == "ls" else parts[-1]
        score = 0.0
        if branch in parts:
            score = 0.85
            if verbs == [verb]:
                score += 1.5
        scores.append(score)
    return scores
