"""Soft type and operation constraints for closely related documentation pages."""

import re
from urllib.parse import urlsplit

# Apply a small number of matching category cues, never force a document.
KINDS = {
    "doc.rust-lang.org": [
        (
            "(?:型|要素|値|入力|引数).{0,8}制約|(?:だけ|型)を(?:引数|受け|許可)|できる型|を実装でき|任意の型|振る舞い|演算子",
            r"/trait[.]",
            0.65,
        ),
        (
            "(?:エラー|失敗|変換できな).*(?:扱|検|受け取|処理|表す|捕|失敗の理由)|エラー型|失敗の種類",
            r"(?:error|err)(?:[a-z]+)?$",
            0.65,
        ),
        ("(?<!不)可変|書き換え|変更可能|内容を変え|変更でき(?!な)", r"mut(?:error|err)?$|cell", 0.5),
        ("一覧|種類|理由|場合分け", r"/enum[.]", 0.32),
        ("キー(?:だけ|のみ|を順)|キーの一覧", r"keys$", 0.6),
        ("値(?:だけ|のみ|を順)|値の一覧", r"values$", 0.6),
        ("木構造|昇順|降順|ソート済み", r"btree", 0.38),
        ("何も指さ|何も指していな|ヌル", r"null", 0.5),
        ("最適化.*(?:防|抑|させない)|省略されない|省略できない|揮発", r"volatile|hint/", 0.55),
        ("型(?:の|ごと).*識別|動的に型|実行時に.*型", r"/any/", 0.5),
        ("スレッド間|送信側|受信側|チャネル", r"mpsc|mpmc|channel", 0.38),
        ("送信側|送り手|送信端", r"sender$", 0.55),
        ("受信側|受け手|受信端", r"receiver$", 0.55),
        ("何度も|繰り返|反復して", r"repeat|cycle", 0.3),
        ("条件.*(?:だけ|合う|除外)|絞り込", r"filter|retain", 0.42),
        ("変換しながら|一つずつ.{0,8}(?:変換|変え)|要素を変換", r"map$", 0.52),
        ("両方を含|両端を含|上限も含|上限の値も含|区切り.*残", r"inclusive", 0.6),
        ("所有|ヒープ|格納|保持|識別子を|を表す型|反復子を作", r"/struct[.]", 0.35),
        ("(?:型|値).*作れるように|戻り値にでき|組み込み.*ように", r"/trait[.]", 0.38),
    ],
    "numpy.org": [
        ("確率論|確率的", r"[.]hermite_e[.]", 0.65),
        ("通常の|べき乗|単項式", r"[.]polynomial[.]polynomial[.]", 0.6),
        (
            "(?:オブジェクト|インスタンス|クラス)",
            r"[.](?:hermitee?|polynomial|legendre|laguerre|chebyshev)[.](?:hermitee?|polynomial|legendre|laguerre|chebyshev)[.]",
            0.58,
        ),
        ("基底|単項式", r"basis$", 0.7),
        ("失敗|一致しな|等しくな|テスト|検証したい", r"[.]testing[.]assert", 0.42),
        ("として参照|として解釈|一部を.*型|フィールド", r"view|getfield|setfield", 0.54),
        ("直列化|復元|シリアライズ", r"dump|save|pickle|load", 0.5),
        ("共有している|共有の有無|共有するか|参照しているか", r"shared|shares|base$", 0.55),
        ("小数|丸め|四捨五入", r"round|around|rint|ceil|floor", 0.35),
        ("例外|警告", r"warn|error|exceptions", 0.42),
        ("英字|アルファベット|字母", r"alpha", 0.5),
        ("空白|スペース", r"space|strip", 0.55),
        ("数字だけ|数を表す|数字か|数字のみ", r"digit|numeric|decimal", 0.5),
        ("要素の数|個数|何個", r"count|size", 0.38),
    ],
    "developer.mozilla.org": [
        ("オブジェクトを作|を自分で作|を新しく作|指定して.*生成|独自の.*作", r"/([^/]+)/\1$", 0.58),
        ("バックグラウンド|サービスワーカー", r"extendable|worker|background", 0.45),
        ("クッキー", r"cookie", 0.38),
        ("プロパティ|属性|表示する.*文|文を取得|説明文を|メッセージを", r"message|description|title|text", 0.49),
        ("入力欄|入力フォーム", r"/htmlinputelement/", 0.4),
        ("音声処理|音を合成|音声の入力|音源", r"audio|wave", 0.48),
        ("トラック|配信中の|ストリーム", r"stream|track", 0.41),
        ("スタイルシート|スタイル規則", r"css|style", 0.35),
        ("子要素|親要素|兄弟要素|要素に", r"element/", 0.34),
        ("イベント.*(?:生成|作りた|作成|自分で作)", r"event/", 0.45),
        ("通知から|イベントから|イベントの.*取り出", r"event/", 0.44),
        ("ベクター|ベクトル画像", r"/svg", 0.55),
    ],
}
RULES = {h: [(re.compile(a), re.compile(b), w) for a, b, w in values] for h, values in KINDS.items()}


def roles(q, host, rows):
    if host not in RULES:
        return [0.0] * len(rows)
    tests = [(p, w) for cond, p, w in RULES.get(host, []) if cond.search(q)]
    out = []
    for row in rows:
        path = urlsplit(row["url"]).path.lower().removesuffix(".html").rstrip("/")
        value = sum(w for pattern, w in tests if pattern.search(path))
        if host == "doc.rust-lang.org":
            if "/intrinsics/" in path or "/arch/" in path or "/simd/" in path:
                if not re.search("内部関数|低水準命令|命令セット|ベクトル演算|並列命令|実験的", q):
                    value -= 0.72
            if "/book/" in path and not re.search("入門|学び|チュートリアル|基本から|仕組み|理解", q):
                value -= 0.4
            if re.search("引数として|制約を|だけを受け", q) and "/struct." in path:
                value -= 0.34
        elif host == "developer.mozilla.org" and path.endswith("_event"):
            if re.search("イベント.*(?:作り|作成|生成|自分で作)|通知から|イベントから|取得したい|を変更したい", q):
                value -= 0.7
        out.append(min(1.0, max(-1.0, value)))
    return out
