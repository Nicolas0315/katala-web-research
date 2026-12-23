"""Bounded bonuses for explicit output types and command scopes in archive URLs."""

import re

ARRAY = (
    ("復号|デコード|バイト.*文字.*戻", r"\.decode\.html"),
    ("符号化|エンコード|文字.*バイト.*変換", r"\.encode\.html"),
    ("多項式|ルジャンドル|エルミート|ラゲール|チェビシェフ", r"\.polynomial\."),
    ("文字列専用|文字列配列自身", r"\.chararray\."),
    ("共有.*メモリ|メモリを共有", r"\.(?:shares_memory|may_share_memory)\.html"),
    ("直列化|シリアライズ|復元可能", r"\.(?:dumps|dump)\.html"),
    ("生のバイト|生バイト|メモリ上の.*バイト", r"\.tobytes\.html"),
    ("一覧に変換|リストに|リストへ", r"\.tolist\.html"),
    ("スカラーとして|標準のスカラー", r"\.item\.html"),
    ("一次元.*(?:位置|何番|添字)", r"\.flatiter\.index\.html"),
    ("多次元.*座標", r"\.flatiter\.coords\.html"),
    ("マスク付|マスクされ|欠損値を隠", r"\.ma\."),
    ("構造化配列|レコード配列", r"\.(?:recarray|rec|lib\.recfunctions)\."),
)
LANGUAGE = (
    ("型別名|型の別名|別名の型|生の.*記述子|型エイリアス", r"/type\."),
    ("定数|円周率|自然対数の底|一周する角度", r"/constant\."),
    ("単精度", "/f32/"),
    ("倍精度", "/f64/"),
    ("特性|トレイト", r"/trait\."),
    ("符号なし", r"/type\.c_u"),
    ("キーワード|構文|予約語", r"/keyword\."),
    ("構造体", r"/struct\."),
    ("符号付き.*整数|符号なし.*整数", r"/primitive\.[iu]"),
    ("外部関数", r"/(?:ffi|os/raw)/"),
    ("スレッド間|排他制御", r"/sync/"),
)
UNITS = (
    ("ボリューム", "volume"),
    ("ネットワーク", "network"),
    ("イメージ", "image"),
    ("ビルダー", "buildx"),
    ("プロファイル", "profile"),
    ("カタログ", "catalog"),
    ("ツール", "tools"),
    ("モデル", "model"),
    ("サービス", "service"),
    ("プラグイン", "plugin"),
    ("サンドボックス|隔離.*環境", "sbx"),
)
ACTIONS = (
    ("一覧|列挙", "ls|list"),
    ("詳細|詳しい|調べ", "inspect"),
    ("消去|削除", "rm|remove"),
    ("新規|作成", "create"),
    ("停止", "stop"),
    ("再起動", "restart"),
    ("ログを|ログの", "logs"),
)


def bias(query, host, rows):
    """Apply no penalty for missing metadata, conflicting requests or negative goals."""
    from operation_keys import matches

    rules = []
    if not re.search("せず|しない|ではなく|以外", query):
        if host == "numpy.org":
            rules = [p for cue, p in ARRAY if re.search(cue, query)]
        elif host == "doc.rust-lang.org":
            rules = [p for cue, p in LANGUAGE if re.search(cue, query)]
        elif host == "docs.docker.com":
            units = [p for cue, p in UNITS if re.search(cue, query)]
            verbs = [p for cue, p in ACTIONS if re.search(cue, query)]
            if "キャッシュ" in query and re.search("消去|削除|掃除", query):
                rules = ["/cache/", "/prune/?$"]
            elif units:
                rules = [f"/{u}/" for u in units]
                if len(verbs) == 1 and not re.search("一覧.*(?:機能|コマンド)|サブコマンド", query):
                    rules.append(f"/(?:{verbs[0]})/?$")
    exact = matches(query, host, rows)
    return [
        min(1.65, sum(0.95 for p in rules if re.search(p, row["url"]))) + 2.6 * score
        for row, score in zip(rows, exact, strict=True)
    ]
