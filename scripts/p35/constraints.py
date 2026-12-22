"""Soft preferences for explicit receivers and conditions shared by related pages."""

import re
from urllib.parse import urlsplit

from roles import roles

# The shortlist can contain multiple methods with the same operation. Use direct
# evidence for the receiver and the requested scope, without excluding other pages.
SCOPE = {
    "doc.rust-lang.org": [
        (r"代入|更新演算", "assign"),
        ("ファイル記述子|記述子", "fn[.]f|fd|file"),
        ("下限.{0,6}(?:なく|決めず|なし|指定せず)|上限だけ", "rangeto"),
        ("上限.{0,6}(?:なく|決めず|なし|指定せず)|下限だけ", "rangefrom"),
        ("(?:終点|終わり|上限|両端|両方).*含(?!ま[ずな]|め[ずな])", "inclusive"),
        ("エラー|失敗|成功", "result|error|err"),
        ("値がある場合|値が存在|値がない場合|値の有無", "option"),
        ("順序|順番|ソート|整列|並び順", "btree|sorted"),
        ("反復子|イテレータ", "struct[.]"),
        ("可変|書き換え|変更可能|変更でき", "mut[.]"),
        ("ハッシュ集合|重複.*許さ|和集合|積集合", "_set|set[.]"),
        ("ハッシュ表|マップ|連想配列", "map"),
        ("片方だけ|一方だけ|対称差", "symmetric"),
        ("消費して|所有権.*移|使い切", "into"),
        ("参照|借りて|借用", "ref|borrow"),
        ("非同期|完了待ち", "async|future|task"),
        ("スレッド|排他|並行", "sync|thread"),
        ("標準出力|標準入力|バッファ", "io/"),
        ("全体で|全体の|グローバル", "global"),
        ("ディレクトリ|ファイル", "fs/|path/"),
        ("外部プログラム|プロセス", "process/"),
        ("符号なし", "u[0-9]|unsigned"),
        ("数値の型|自作|独自", "trait[.]"),
        ("読み書き|入出力", "io/"),
        ("集合|セット", "set"),
        ("キュー", "queue|deque"),
    ],
    "docs.docker.com": [
        ("組織", "enterprise|organization|security"),
        ("アクセス権|権限|役割", "roles|permissions|access"),
        ("クラスタ|管理ノード|ワーカーノード", "swarm"),
        ("複数.*(?:サービス|コンテナ)|構成ファイル|定義ファイル", "compose"),
        ("グラフィカル|画面上|画面から|デスクトップ", "desktop|gui"),
        ("画面を使わず|端末から|コマンド|一覧表示", "/cli/"),
        ("レジストリ|配布元", "registry"),
        ("初めて|最初の|入門", "quickstart|getting-started|tutorial|install"),
        ("公開サービス|公開イメージ|リポジトリ", "docker-hub"),
        ("脆弱性", "scout"),
        ("脆弱性.*(?:無視|例外)", "exceptions"),
        ("リポジトリ.*自動|継続的|自動ビルド", "/ci/|/builds/|actions"),
        ("構築|ビルド", "build"),
        ("ネットワーク|通信網", "network"),
        ("ディスク|記憶領域|保存先", "storage|volume|disk"),
        ("カスタマイズ|独自|カスタム", "custom|advanced"),
        ("署名|証明書", "cert|sign|trust"),
        ("トラブル|解決|動かない|不具合", "troubleshoot|debug"),
        ("リソース|上限|制限", "resource|limit"),
        ("監視|測定|計測", "monitor|metric|stats"),
        ("ログ", "log"),
    ],
    "docs.kernel.org": [
        ("カーネル開発|カーネル内|実装|関数|構造体", "core-api"),
        ("管理者|システム管理|起動時", "admin-guide"),
        ("追跡|計測|トレース|イベントを記録", "trace"),
        ("実行時間|スケジュール|優先度", "scheduler"),
        ("メモリ|ページ|割り当て", "/mm/|memory|page"),
        ("電力|休止|復帰", "power"),
        ("ファイルシステム|マウント|ファイルの内容", "filesystems"),
        ("ネットワーク|パケット|通信|ソケット|転送", "networking"),
        ("統計|会計|集計", "accounting|stat"),
        ("パフォーマンス|最適化|性能", "perf|optim"),
    ],
    "developer.mozilla.org": [
        ("選択欄|選択リスト|選択肢", "select|option"),
        ("ボタン", "button"),
        ("入力欄", "input|textarea"),
        ("フォーム", "form|input|button|select"),
        ("文書|ドキュメント", "document"),
        ("属性", "attr"),
        ("兄弟要素|親要素", "element"),
        ("ドラッグ", "drag|drop"),
        ("クリップボード", "clipboard"),
        ("マウス", "mouse|pointer"),
        ("サーバー|要求|応答", "response|request|server"),
        ("性能|計測|測定", "performance"),
        ("読み込み|転送", "resource|load|read"),
        ("アニメーション", "animation"),
        ("通知の", "notification"),
        ("ストリーム|流れ", "stream"),
        ("ウィンドウ", "window|viewport"),
        ("音声|オーディオ", "audio|media"),
        ("映像|動画", "video|media"),
        ("描画|キャンバス", "canvas|webgl|render"),
        ("バックグラウンド|ワーカー", "worker|background"),
        ("表の|テーブル", "table"),
        ("キーを押|キーボード", "key"),
        ("位置情報|緯度|経度", "geolocation|coordinate"),
        ("変化を検知|変化を知|発生を検出", "event|observer"),
    ],
}


def preferences(query, host, rows):
    patterns = [re.compile(target) for word, target in SCOPE.get(host, ()) if re.search(word, query)]
    weight = 0.3 / max(1, len(patterns)) ** 0.5
    return [
        score(query, row)
        + qualifier(query, host, row)
        + weight * sum(bool(p.search(row["url"].lower())) for p in patterns)
        + 0.75 * role
        for row, role in zip(rows, roles(query, host, rows), strict=True)
    ]


def score(query, row):
    u = row["url"]
    host = urlsplit(u).hostname
    leaf = u.rsplit("/", 1)[-1].removesuffix(".html")
    key = leaf.lower()

    def match(x):
        return bool(re.search(x, query))

    def has(x):
        return bool(re.search(x, u.lower()))

    if host == "numpy.org":
        # Distinguish the receiver of a method from the argument of a general function.
        sub = key.split(".")[1:-1]
        if match("マスク|無効な値|欠損を隠|欠損.*印"):
            if "ma" not in sub:
                return -1.0
            if "masktype" in sub:
                return -1
            if "maskedarray" in sub:
                return 0.6 if match("配列|された") else 0.2
            if "masked_array" in sub:
                return -0.08
            return 0.35
        for pattern, scope in [
            ("ファイル.*対応|メモリマップ|ファイル上の配列", "memmap"),
            ("レコード配列|構造化配列", "recarray"),
            ("レコード", "record"),
            ("チェビシェ[フブ]", "chebyshev"),
            ("ラゲール", "laguerre"),
            ("ルジャンドル", "legendre"),
            ("エルミ[ーッ]ト", "hermite"),
            ("データ型.*(?:情報|名前|項目|フィールド)", "dtype"),
            ("行列(?:の|に|を|型|で)|二次元の行列", "matrix"),
            ("乱数|分布から|無作為", "random"),
        ]:
            if match(pattern):
                if scope in ("hermite", "laguerre", "legendre", "chebyshev"):
                    expect_instance = match("オブジェクト|クラス|インスタンス")
                    if not any(scope in t for t in sub):
                        return -1.4
                    return 0.7 if (len(sub) >= 3) == expect_instance else -0.25
                if scope == "matrix" and "linalg" in sub:
                    return 0.25
                return 1.0 if scope in sub else (0.3 if "matlib" in sub and scope == "matrix" else -0.4)
        if any(x in sub for x in ["record", "recarray", "memmap", "matrix", "ma", "polynomial", "random"]):
            return -0.9
        return 0.0
    if host == "doc.rust-lang.org":
        a = 0
        if leaf.startswith(("struct.", "fn.")) and any(
            x in u for x in ["/slice/", "/str/", "/ptr/", "/iter/", "/vec/", "/collections/", "/option/", "/result/"]
        ):
            # Contrast explicit qualifiers when present, including direction and remainder handling.
            pairs = [
                ("可変|変更でき|書き換え|変更可能|書き込み|書き戻|変更しながら", key.endswith("mut")),
                ("末尾から|終わりから|逆順|後ろから|後方から", bool(re.search("[.]r(?:split|chunks|match|find)", key))),
                ("余り|余った|端数|ぴったり|ちょうど|割り切れ", "exact" in key),
                ("(?:境界|区切).*(?:含(?!ま[ずな]|め[ずな])|残)", "inclusive" in key),
                ("指定.*(?:個|回)|個数|回数|上限|最大|までしか", bool(re.search("(?:split|repeat)_?n(?:mut)?$", key))),
            ]
            for term, found in pairs:
                wanted = match(term)
                if wanted != found:
                    a -= 0.6
                elif wanted:
                    a += 0.45
        if match("トレイト|独自の型|自作の型|実装でき|実装したい|型であること|ようにしたい") and key.startswith(
            "trait."
        ):
            a += 0.7
        if match("反復子|イテレータ|構造体|表す型"):
            if key.startswith("struct."):
                a += 0.6
        if ("nightly-only" in row["summary"] or has("/intrinsics/|/arch/")) and not match(
            "実験的|内部関数|命令セット|不安定"
        ):
            a -= 0.7
        if key == "index" and not match("一覧|まとめ|モジュール"):
            a -= 0.35
        return a
    if host == "developer.mozilla.org":
        e = match("に通知|イベント|ときに|されたとき|したとき|変化を検知|変化を検出")
        if e and key.endswith("_event"):
            return 0.65
        if not e and key.endswith("_event"):
            return -0.4
        if leaf == u.split("/")[-2] and match("を作成|を生成|を作り|新しい"):
            return 0.6
        return 0.0
    if host == "docs.docker.com":
        for pattern, scope in [
            ("ウィンドウズ", "windows|wsl"),
            ("マック", "mac"),
            ("デビアン", "debian"),
            ("ウブンツ", "ubuntu"),
            ("複数の?サービス|構成ファイル", "compose"),
            ("組織の|組織で|組織内", "security|enterprise|organization"),
            ("クラスタ", "swarm"),
            ("常駐", "daemon"),
            ("デスクトップ", "desktop"),
        ]:
            if match(pattern):
                return 0.4 if has(scope) else -0.3
    return 0.0


# Prefer a compatible operation and receiver, even when two pages have the same title.
def qualifier(query, host, row):
    path = urlsplit(row["url"]).path.lstrip("/").lower().rstrip("/").removesuffix(".html")

    def match(regex):
        return bool(re.search(regex, query))

    def agree(regex):
        return bool(re.search(regex, path))

    if host == "doc.rust-lang.org":
        leaf = path.split("/")[-1]
        value = 0.0
        if agree(r"/(?:collections|slice|str|iter|array|vec)/struct\.|/collections/.*/struct\."):
            if leaf.startswith("struct.into"):
                value += 0.45 if match("消費|所有権|使い切|所有する") else -0.55
            if match("借用|参照のまま|移さず|消費せず"):
                value -= 0.75 if "into" in leaf else 0.0
            if match("ハッシュ表|ハッシュマップ|ハッシュ集合|ハッシュセット|木構造|平衡木"):
                value += 0.35 if agree(r"collections/\w+/") else 0.0
            if match("区切|分割"):
                if match("残|含|取り除かず|区切りごと") and "inclusive" in leaf:
                    value += 0.8
            if match("両方.*一方|片方.*だけ|どちらか一方") and "symmetric" in leaf:
                value += 0.65
            if match("バイト") and "bytes" in leaf:
                value += 0.5
        if match("関数を|関数で|関数から|呼び出し"):
            value += 0.55 if leaf.startswith("fn.") else 0.0
        if match("非同期|将来|完了を待"):
            value += 0.4 if agree("/task/|/future/") else 0.0
        if match("範囲|区間") and "range" in leaf:
            if match("含む|含め(?!ず|な)|両端|閉区間"):
                value += 0.65 if "inclusive" in leaf else -0.5
            if match("含ま[ずな]|含め[ずな]|未満|直前"):
                value -= 0.5 if "inclusive" in leaf else 0.0
        if match("文字列|文字の列") and agree("/str/|/string/"):
            value += 0.35
        if match("スライス") and agree("/slice/"):
            value += 0.35
        if match("入力|出力|読み取|読み出|読み込|読め|書き込") and agree("/io/"):
            value += 0.45
        return max(-1.0, min(1.0, value))
    if host == "numpy.org":
        if match("行列") and not match("行列式|行列積|行列分解") and agree("[.]matrix[.]"):
            return 0.6
        if match("低次|昇べき") and agree("[.]polynomial[.]"):
            return 0.55
        if match("列の名前|フィールド|レコード") and agree("[.]recarray[.]|[.]record[.]"):
            return 0.4
        if match("マスク") and agree("[.]ma[.]"):
            if match("マスク.*配列|配列.*マスク") and "maskedarray" in path:
                return 0.35
        if match("文字列|文字の配列") and agree("[.]strings[.]|[.]char[.]"):
            if match("メソッド|オブジェクト|専用配列|専用の配列") and "chararray" in path:
                return 0.5
            if match("関数|操作") and "strings" in path:
                return 0.5
        if match("以上|以下") and path.endswith("_equal"):
            return 0.5
        if match("逆関数|逆三角") and re.search("[.]arc", path):
            return 0.4
    if host == "docs.docker.com":
        cli = path.startswith("reference/cli/")
        if match("端末から|コマンド|端末で|画面を使わず") and not match("端末を使わず|コマンド.*(?:使わず|使わない)"):
            return 0.5 if cli else -0.3
        if match("デスクトップ|画面から|画面上|管理画面|画面で|コマンド.*使わず"):
            if cli:
                return -0.85
            if agree("desktop|gui|admin-console"):
                return 0.5
        if match("操作手順|手順を|入門|練習|学び|初めて|最初に"):
            if agree("how-tos|tutorial|quickstart|getting-started"):
                return 0.55
        if match("クラスタ|管理ノード|ワーカーノード") and agree("/swarm/"):
            return 0.55
        if match("複数.*(?:サービス|コンテナ)|構成ファイル"):
            if match("記述|書きた|変数|書く|設定項目|定義したい"):
                return 0.55 if "compose-file" in path else -0.15
            if "compose" in path:
                return 0.35
        if match("リポジトリ.*(?:処理|自動)|継続的|自動ビルド|ワークフロー") and agree("/ci/|/builds/"):
            return 0.55
        if match("管理したい|管理する") and agree("/manage$|/management$"):
            return 0.35
        if match("ポリシー|方針") and agree("polic"):
            return 0.5
        if match("失敗|原因|調査|不具合|動かない|診断") and agree("troubleshoot|debug|issue|diagnos"):
            return 0.55
        if match("初期設定|インストール|導入|セットアップ") and agree("install|setup|set-up"):
            return 0.55
        if match("監視|記録|ログ") and "logging" in path and not cli:
            return 0.3
    return 0.0
