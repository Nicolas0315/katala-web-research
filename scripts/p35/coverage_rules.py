"""Evidence for module-level documentation and specific actions."""

import re
from functools import lru_cache

MODULES = {
    "collections/vec_deque": "両端.*キュー|リングバッファ.*(?:追加|取り出)",
    "collections/hash_map": "ハッシュ(?:表|マップ).*キー.*値|キー.*値.*ハッシュ表",
    "collections/hash_set": "ハッシュ(?:表|化).*集合|集合.*ハッシュ表",
    "collections/btree_set": "木構造.*順序.*集合|順序.*集合.*木構造",
    "collections/linked_list": "双方向.*連結リスト|連結リスト.*両端",
    "sync/atomic": "(?:スレッド|共有).*(?:不可分|アトミック)|原子的.*(?:更新|操作)",
    "boxed": "ヒープ.*(?:所有|単独).*ポインタ|ヒープ.*ポインタ.*所有",
    "option": "値.*(?:ない場合|存在しな|何もない).*型|省略可能な値",
    "result": "成功.*失敗.*(?:戻り値|型)|戻り値.*成功.*失敗",
    "string": "可変長.*文字列.*所有|所有.*可変長.*文字列",
    "borrow": "借用.*所有.*変換|所有.*借用.*切り替",
    "range/legacy": "(?!.*(?:新し|置き換))(?:以前|古い|従来).*範囲型",
    "range": "範囲型.*置き換|(?:新しい|置き換え).*範囲型",
    "io/prelude": "入出力.*(?:一括|まとめて|一度に).*(?:取り込|インポート)",
    "ffi/c_str": "(?:ヌル|ゼロ).*終端.*文字列|終端.*ヌル.*文字列",
    "ffi/os_str": "基本ソフト.*文字列.*(?:所有|借用)",
    "os/fd": "ファイル記述子.*(?:借用|所有)",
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
    "time": "経過時間.*時刻|時刻.*経過時間|経過時間.*計測|時刻.*時間間隔",
    "collections": "コレクション.*使い分け|データ構造.*選択",
    "iter": "反復子.*(?:変換|組み合わせ|組み合わ)|イテレータ.*連結",
    "fmt": "書式指定.*文法|書式.*指定.*出力|書式指定.*構文",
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
        ("ベクター.*文字列リスト.*(?:総数|個数)", "/svgstringlist/numberofitems"),
        ("データ要素.*機械.*値", "/htmldataelement/value"),
        ("ベクター.*別形式.*縦", "/svgforeignobjectelement/y"),
        ("バイナリ.*塊.*文字列", "/blob/text"),
        ("画像.*含.*読み込み.*完了", "/window/load_event"),
        ("アニメーション.*タイムライン.*変更", "/animation/timeline"),
        ("復号.*不正.*例外", "/textdecoder/fatal"),
        ("音声.*音量.*ノード.*作成", "/baseaudiocontext/creategain"),
        ("(?:独自|カスタム)プロパティ.*登録", "/css/registerproperty_static"),
        ("要素.*タイムライン.*(?:終点|終了)", "/viewtimeline/endoffset"),
        ("バックグラウンド同期.*イベント.*タグ", "/syncevent/tag"),
        ("マウス.*(?:表示領域|ビューポート).*上端|マウス.*縦座標.*ビューポート", "/mouseevent/clienty"),
        ("ベクター.*(?:曲線|パス).*文字.*間隔", "/svgtextpathelement/spacing"),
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
        ("(?:コンテナ|クラウド).*(?:課金|利用料金).*確認", "/offload/usage"),
        ("(?:外部|連携).*鍵保管庫.*(?:列挙|一覧)", "/mcp/secret/ls"),
        ("(?:連携|外部).*秘密情報.*鍵保管庫.*(?:登録|設定)", "/mcp/secret/set"),
        ("隔離環境.*ログレベル.*確認.*変更", "/daemon/log-level"),
        ("デスクトップ.*クラスタ.*設定", "/desktop/kubernetes"),
        ("エージェント.*(?:計算専用|計算機|電卓)", "/tools/calculator"),
        ("エージェント.*リンク.*開", "/tools/open-url"),
        ("(?:複数.*イメージ|一括).*ビルド.*設定ファイル", "/build/bake/reference"),
        ("隔離.*ネットワーク.*(?:規則|ルール).*(?:取り除|削除)", "/policy/rm/network"),
        ("推論モデル.*(?:実行基盤|ランナー).*停止", "/model/stop-runner"),
        ("隔離.*(?:ファイル|ディレクトリ).*コピー", "/sbx/cp"),
        ("隔離環境.*常駐プロセス", "/sbx/daemon"),
        ("脆弱性.*連携.*(?:種類|一覧)", "/scout/integration/list"),
        ("カタログ.*(?:削除|消去)", "/catalog/rm"),
        ("鍵保管庫.*(?:削除|消去)", "/pass/rm"),
        ("エージェント.*分散トレース", "/docker-agent/configuration/opentelemetry"),
        ("エージェント.*モデル.*(?:提供元|接続設定)", "/getting-started/set-up-a-model"),
    ),
    "docs.kernel.org": (
        ("シャドウ.*ページテーブル", "/kvm/x86/mmu.html"),
        ("メディアコントローラ.*(?:登録|接続)", "/media/mc-core.html"),
        ("汎用入出力.*コントローラ.*ドライバ", "/gpio/driver.html"),
        ("ファームウェア.*コールバック", "/pldmfw/driver-ops.html"),
        ("音声.*プラットフォームドライバ", "/soc/platform.html"),
        ("デジタル音声.*(?:伝送|インターフェース)", "/soc/dai.html"),
        ("サウンドカード.*(?:設定|有効)", "/sound/alsa-configuration.html"),
        ("基板管理.*(?:通信|ドライバ)", "/driver-api/ipmi.html"),
        ("シリアルバス.*(?:表示灯|点灯)", "/leds/ledtrig-usbport.html"),
        ("(?:ドライバ|周辺機器).*直接転送エンジン", "/dmaengine/client.html"),
        ("(?:ゲームポート|ゲーム用.*端子).*ドライバ", "/gameport-programming.html"),
        ("メモリ.*アクセス.*監視.*(?:モデル|設計)", "/damon/design.html"),
        ("カーネル.*アドレス空間.*ホスト", "/uml/nommu-uml.html"),
    ),
    "numpy.org": (
        ("(?:最後|末尾).*二.*軸.*転置", ".ndarray.mt.html"),
        ("(?:各列|フィールド).*書式.*(?:型|レコード)", ".rec.format_parser.html"),
        ("任意.*次元.*べき基底.*評価", ".polynomial.polyvalnd.html"),
        ("文字列.*辞書順.*前", ".strings.less.html"),
        ("マスク付き配列.*非ゼロ.*添字", ".maskedarray.nonzero.html"),
        ("配列.*正接.*(?:角度|逆関数)", ".arctan.html"),
        ("配列.*十進数字|十進数字.*要素", ".isdecimal.html"),
    ),
}


_ACTIONS = [(host, re.compile(expr), suffix) for host, rules in ACTIONS.items() for expr, suffix in rules]
_MODULES = [(name, re.compile(expr)) for name, expr in MODULES.items()]


@lru_cache(maxsize=128)
def action(q):
    if re.search("ではなく|せず|以外|代わりに|しない", q):
        return None
    found = [(host, suffix) for host, expr, suffix in _ACTIONS if expr.search(q)]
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
    found = [k for k, v in _MODULES if v.search(q)]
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
