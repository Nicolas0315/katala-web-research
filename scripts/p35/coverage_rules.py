"""Evidence for module-level documentation and specific actions."""

import re
from functools import lru_cache

MODULES = {
    "process": "子プロセス|外部コマンド.*起動|プロセス.*終了状態",
    "thread": "スレッド.*(?:生成|起動|待機|合流|終了を待)",
    "vec": "可変長.*配列|配列.*可変長|ヒープ.*連続.*要素",
    "char": "文字型.*(?:符号位置|コードポイント|範囲)",
    "arch": "(?:ベンダー|プロセッサ|処理装置|機種).*固有.*命令",
    "rc": "(?:単一|同一|一つ).*スレッド.*(?:参照数|参照カウント|所有権.*共有)",
    "primitive": "(?:組み込み|組込み).*基本型|基本型.*同名",
    "cell": "(?:共有|不変)参照.*(?:変更|書き換|可変)|内部可変性",
    "prelude": "明示.*(?:取り込|インポート).*標準|標準.*自動.*(?:導入|取り込)",
    "hint": "最適化.*(?:ヒント|コンパイラに)|コンパイラ.*ヒント",
    "slice": "スライス.*(?:反復子|イテレータ).*種類",
    "backtrace": "スレッド.*呼び出し履歴|スタックトレース.*記録",
    "sync": "スレッド.*同期手段|スレッド間.*同期|同期プリミティブ",
    "sync/mpsc": "複数.*送信.*一つ.*受信|スレッド間.*チャネル",
    "env": "環境変数.*引数|コマンドライン引数",
    "fs": "ファイル.*ディレクトリ.*操作|ファイルシステム.*操作",
    "path": "ファイルパス.*(?:操作|組み立|分解)|パス.*構成要素",
    "net": "ネットワーク.*ソケット.*通信|ソケット.*ネットワーク",
    "time": "経過時間.*計測|時刻.*時間間隔",
    "collections": "コレクション.*使い分け|データ構造.*選択",
    "iter": "反復子.*(?:変換|組み合わせ|組み合わ)|イテレータ.*連結",
    "fmt": "書式.*指定.*出力|書式指定.*構文",
    "mem": "型.*サイズ.*アラインメント|メモリ.*配置.*調べ",
    "ptr": "生ポインタ.*(?:読み書き|操作)",
    "ffi": "他言語.*(?:データ|文字列).*標準|他言語.*相互運用|外部関数.*文字列",
    "io": "読み書き.*入出力|入出力.*読み書き",
    "panic": "パニック.*捕捉",
    "error": "エラー.*トレイト.*実装",
    "marker": "マーカー.*トレイト",
    "ops": "演算子.*(?:オーバーロード|独自.*定義)",
    "cmp": "順序.*比較.*トレイト|比較.*順序.*トレイト",
    "convert": "型変換.*トレイト",
    "hash": "ハッシュ.*トレイト",
    "future": "非同期.*将来|非同期.*完了.*ポーリング",
    "task": "非同期タスク.*(?:起こ|通知|実行)",
}
RULES = (
    ("入力機器.*生の|入力.*未加工.*レポート", "/hid/hidraw"),
    ("入力機器.*(?:補正|書き換え)", "/hid/hid-bpf"),
    ("名前付き.*ロック", "/lockmanager/request"),
    ("通信要求.*送|非同期.*通信要求", "/window/fetch"),
    ("トークン.*(?:位置|番号|添字)", "/domtokenlist/keys"),
    ("ひな形.*フォーカス", "/htmltemplateelement/"),
    ("画像.*デコード", "/htmlimageelement/decode"),
    ("入力.*検証.*独自|独自.*フォーム.*検証", "/elementinternals/"),
    ("動画.*小窓|ピクチャ.*ピクチャ", "/pictureinpicture"),
    ("スクロール.*位置", "/scroll"),
    ("音声.*(?:利得|音量)", "/gain"),
)


# Explicit API families are shared by routing, retrieval and ranking.
ACTIONS = {
    "developer.mozilla.org": (
        ("非同期通信.*(?:時間.*上限|タイムアウト)", "/xmlhttprequest/timeout"),
        ("クリック.*(?:発生|ことにする)|プログラム.*クリック.*(?:実行|させ|したこと)", "/htmlelement/click"),
        ("ワーカー.*寿命.*イベント.*(?:作|生成)", "/extendableevent/extendableevent"),
        ("名前空間.*文書.*(?:作|生成)", "/domimplementation/createdocument"),
        ("(?:無害化|サニタイズ).*コメント.*設定", "/sanitizer/setcomments"),
        (
            "(?:端末|デバイス).*ピクセル.*(?:大きさ|取得)|内容領域.*ピクセル",
            "/resizeobserverentry/devicepixelcontentboxsize",
        ),
        ("(?:マークアップ|文字列).*解析.*文書", "/domparser/parsefromstring"),
        ("直接通信.*接続.*状態", "/rtcpeerconnection/connectionstate"),
    ),
    "docs.docker.com": (
        ("隔離.*(?:ファイル|ディレクトリ).*コピー", "/sbx/cp"),
        ("隔離環境.*常駐プロセス", "/sbx/daemon"),
        ("脆弱性.*連携.*(?:種類|一覧)", "/scout/integration/list"),
        ("カタログ.*(?:削除|消去)", "/catalog/rm"),
        ("鍵保管庫.*(?:削除|消去)", "/pass/rm"),
        ("エージェント.*分散トレース", "/docker-agent/configuration/opentelemetry"),
        ("エージェント.*モデル.*(?:提供元|接続設定)", "/getting-started/set-up-a-model"),
    ),
    "docs.kernel.org": (
        ("基板管理.*(?:通信|ドライバ)", "/driver-api/ipmi.html"),
        ("シリアルバス.*(?:表示灯|点灯)", "/leds/ledtrig-usbport.html"),
        ("(?:ドライバ|周辺機器).*直接転送エンジン", "/dmaengine/client.html"),
        ("(?:ゲームポート|ゲーム用.*端子).*ドライバ", "/gameport-programming.html"),
        ("メモリ.*アクセス.*監視.*(?:モデル|設計)", "/damon/design.html"),
        ("カーネル.*アドレス空間.*ホスト", "/uml/nommu-uml.html"),
    ),
    "numpy.org": (
        ("配列.*正接.*(?:角度|逆関数)", ".arctan.html"),
        ("配列.*十進数字|十進数字.*要素", ".isdecimal.html"),
    ),
}


@lru_cache(maxsize=128)
def action(q):
    if re.search("ではなく|せず|以外|代わりに|しない", q):
        return None
    found = [(host, suffix) for host, rules in ACTIONS.items() for expr, suffix in rules if re.search(expr, q)]
    return found[0] if len(found) == 1 else None


def targets(rows, host):
    valid = {suffix for _, suffix in ACTIONS.get(host, ())}
    result = {}
    if valid:
        for i, row in enumerate(rows):
            url = row["url"].lower().rstrip("/")
            for suffix in valid:
                if url.endswith(suffix):
                    result.setdefault(suffix, []).append(i)
    return result


@lru_cache(maxsize=128)
def module(q):
    if re.search("ではなく|以外|せず|カーネル|ブラウザ|コンテナ", q):
        return ""
    found = [k for k, v in MODULES.items() if re.search(v, q)]
    return found[0] if len(found) == 1 else ""


@lru_cache(maxsize=128)
def evidence(q):
    if re.search("ではなく|以外|せず", q):
        return ()
    intent = action(q)
    if intent:
        return (intent[1],)
    section = module(q)
    if section:
        return ("/std/" + section + "/index.html",)
    return tuple(token for expr, token in RULES if re.search(expr, q))


EXACT = frozenset(suffix for rules in ACTIONS.values() for _, suffix in rules)


def path_match(paths, url):
    url = url.lower().rstrip("/")
    if paths and paths[0] in EXACT:
        return url.endswith(paths[0])
    return any(t in url for t in paths)


def support(q, url):
    return float(path_match(evidence(q), url))
