"""Japanese text overlap and symmetric constraints on query and document roles."""

import math
import re
import unicodedata
from collections import defaultdict

import numpy as np

# Pairs describe document families rather than target pages. Multiple constraints may match.
FAMILIES = {
    "numpy.org": (
        ("欠損|マスク|無効な|欠測|隠した", "numpy[.]ma[.]"),
        ("行列", "[.]matrix[.]"),
        ("レコード|構造化", "[.]rec(?:array|ord)?[.]"),
        ("ファイルに対応|ファイルを対応|メモリマップ|メモリに対応", "[.]memmap[.]"),
        ("文字列|文字の|文字配列", "[.](?:char|strings)[.]"),
        ("配列|次元", "[.]ndarray[.]"),
        ("非数|欠損値|欠測値", "[.]nan"),
        ("多項式|級数|係数", "polynomial"),
        ("エルミート|エルミット", "hermite"),
        ("確率論|確率的|確率型", "hermite_e"),
        ("チェビシェフ|チェビシェブ", "chebyshev"),
        ("ラゲール", "laguerre"),
        ("ルジャンドル", "legendre"),
        ("乱数|分布|標本抽出", "[.]random[.]"),
        ("フーリエ|周波数", "[.]fft[.]"),
        ("真偽|論理", "bool|logical"),
        ("比較|等し|一致", "equal|compar"),
        ("根|零点|方程式", "root"),
        ("積分", "integ|int[.]"),
        ("微分|導関数", "deriv|der[.]"),
        ("逆三角|逆双曲線|逆関数|アーク|逆正|逆余", "arc"),
        ("双曲", "(?:sin|cos|tan)h"),
        ("正弦|サイン", "sin"),
        ("余弦|コサイン", "cos"),
        ("正接|タンジェント", "tan"),
        (
            "オブジェクト|クラス|インスタンス",
            "(?:polynomial|hermite|chebyshev|laguerre|legendre)[.](?:polynomial|hermite|chebyshev|laguerre|legendre)[.]",
        ),
        ("データ型|型の", "dtype"),
        ("マスクされた配列|マスク付き配列|マスク配列", "[.]maskedarray[.]"),
        ("レコード配列|構造化配列", "[.]recarray[.]"),
        ("ファイル", "file|memmap"),
        ("文字列配列|文字の配列|文字列の配列", "[.]chararray[.]|[.]strings[.]"),
        ("条件|真偽|論理", "where|bool|all|any|logical"),
    ),
    "doc.rust-lang.org": (
        ("変えられ|変更可能|可変|書き換|変更でき|書き込", "mut"),
        ("末尾から|逆順|後ろから|後方から", "rev|[.]r(?:split|chunks|match|find)"),
        ("余り|余った|端数|ぴったり|ちょうど|同じ長さ", "exact"),
        ("含め|区切りを残|区切り文字も", "inclusive"),
        ("反復子|イテレータ|一つずつ|順に|順番に", "/iter/|iter|[.]struct|struct[.]"),
        ("スライス|配列の一部", "/slice/"),
        ("配列|要素列", "/array/|/vec/|/slice/"),
        ("文字列|文字の並び", "/str/|/string/"),
        ("文字を|文字の|一文字", "/char/|chars"),
        ("ポインタ|メモリの番地", "/ptr/|ptr"),
        ("非同期|完了を待", "/future/|/task/"),
        ("同期|複数のスレッド|排他|ロック", "/sync/"),
        ("スレッド", "/thread/|/sync/"),
        ("ハッシュ表|ハッシュマップ", "hash_map|hashmap"),
        ("ハッシュ集合|ハッシュセット", "hash_set|hashset"),
        ("集合|重複なく|重複を許さ", "set"),
        ("キー|連想配列", "map"),
        ("整列|キー順|ソート|順序を保", "btree"),
        ("ファイル|ディレクトリ", "/fs/"),
        ("入出力|読み取り|読み込|出力|ストリーム", "/io/"),
        ("パス|拡張子", "/path/"),
        ("プロセス|外部プログラム", "/process/"),
        ("環境変数|作業ディレクトリ", "/env/"),
        ("通信|アドレス|ソケット", "/net/"),
        ("失敗|エラー", "error|err[.]"),
        ("独自の型|自作の型|演算子|実装|特性|トレイト", "trait[.]"),
        ("列挙|種類を|種別", "enum[.]"),
        ("保持|反復子|構造体", "struct[.]"),
        ("マクロ|コンパイル時", "macro[.]"),
        ("変更せず|共有参照|読み取り専用", "(?<!mut)[.]html$"),
        ("個数|回数|上限|指定した数|指定した回|何個|最大|個まで", "n(?:mut)?[.]html|take"),
        ("作業フォルダ|パス|ディレクトリ|ファイル", "fs|dir|path"),
        ("ファイル記述子|記述子|ハンドル", "/os/|[.]f[ch]|fd"),
        ("書式|表示|進数|文字列として", "fmt"),
        ("一度|一つだけ|値がある|存在する場合", "once|option|result"),
        ("成功|失敗|例外", "result|error|err"),
        ("幅|窓|重複|ずつずら", "windows"),
        ("境界|区切|分け|分割", "split|chunks"),
        ("要素を変換|対応させ|変換し", "map"),
        ("除外|だけ残|絞り込|条件に合", "filter|retain"),
        ("前後|両側|両端", "double|deque"),
        ("範囲|区間", "range"),
        ("取得したい関数|関数で|関数を|呼び出し", "fn[.]"),
    ),
    "docs.docker.com": (
        ("デスクトップ|端末|マック|ウィンドウズ", "/desktop/"),
        ("マック|マッキントッシュ", "mac"),
        ("ウィンドウズ", "windows|wsl"),
        ("デビアン", "debian"),
        ("ウブンツ", "ubuntu"),
        ("フェドラ", "fedora"),
        ("仮想マシン|リナックス", "linux"),
        ("インストール|導入|セットアップ", "install|setup|getting-started"),
        ("ログ|記録先", "log"),
        ("キャッシュ", "cache"),
        ("認証|サインイン|ログイン", "auth|login|sign-in|sso"),
        ("アクセス|権限|許可", "permission|access|role|security"),
        ("記憶領域|ボリューム|保存領域", "volume|storage"),
        ("ネットワーク|接続|ポート", "network|connect|port"),
        ("組織|管理者|メンバー|権限|認証", "security|enterprise|organization|permission"),
        ("公開サービス|リポジトリ|配布サービス", "docker-hub"),
        ("クラスタ|管理ノード|作業ノード", "swarm"),
        ("構成ファイル|複数サービス|複数のサービス|複数コンテナ|定義ファイル", "compose"),
        ("自動処理|継続的|自動化", "/ci/|actions"),
        ("ビルド|構築", "build"),
        ("常駐|デーモン", "daemon|engine"),
        ("脆弱性|依存物|依存関係", "scout"),
        ("一覧|削除|停止|コマンド", "/cli/"),
        ("設定|制限|導入|連携|自動", "(?<!cli)/[^/]+/[^/]+/$"),
    ),
    "docs.kernel.org": (
        ("追跡|トレース|イベントを記録", "trace"),
        ("ファイルシステム|マウント", "filesystems"),
        ("通信|ネットワーク|パケット|転送|ソケット", "networking"),
        ("メモリ|ページ", "/mm/|memory|page"),
        ("スケジュール|タスク|実行時間", "sched"),
        ("カーネル内|カーネルの|カーネル側", "core-api"),
        ("起動時|管理者|起動中", "admin-guide"),
        ("消費電力|休止|スリープ", "power|suspend"),
    ),
    "developer.mozilla.org": (
        ("通知|変化した|されたとき|イベント|発生|検出|検知", "_event"),
        ("生成したい|新し[くい]|作成|作りたい", "/create|/new"),
        ("文書|ドキュメント", "document/"),
        ("要素", "element/"),
        ("ウィンドウ|画面", "window/|screen/|viewport"),
        ("ボタン", "button|mouse"),
        ("フォーム|入力欄", "form|input"),
        ("マウス|ポインタ", "mouse|pointer"),
        ("タッチ|指で", "touch"),
        ("音声|音の|オーディオ", "audio"),
        ("動画|映像", "video|media"),
        ("メッセージ", "message|worker"),
        ("画像", "image"),
        ("アニメーション", "animation"),
        ("ストリーム", "stream"),
        ("応答|リクエスト|送信要求", "request|response"),
        ("処理時間|測定|バイト数|計測", "performance"),
        ("座標|長方形", "rect|point|matrix"),
        ("ワーカー|バックグラウンド", "worker"),
        ("ベクター|ベクトル画像", "svg"),
        ("スタイル|スタイルシート", "css|style"),
    ),
}
COMPILED = {h: [(re.compile(a), re.compile(b)) for a, b in pairs] for h, pairs in FAMILIES.items()}

DROP = re.compile(r"したい|について|するため|ください|を使って|どうすれば|したいです|したいのですが|の方法")
ALIASES = [
    (re.compile(k), v)
    for k, v in (
        ("イテレータ[ー]?", "反復子"),
        ("フォルダ[ー]?", "ディレクトリ"),
        ("ワーカー", "バックグラウンド"),
        ("取り出|取得|読み出", "取得"),
        ("メモリー", "メモリ"),
        ("レポジトリ", "リポジトリ"),
        ("つな[ぐげ]|繋[ぐげ]", "連結"),
        ("ポインター", "ポインタ"),
        ("検知|検出", "検出"),
        ("合計|総和", "合計"),
        ("書き換え|変更|書換", "変更"),
        ("削除|取り除|消去", "削除"),
        ("並べ替え|並び替え", "ソート"),
        ("二乗|自乗", "二乗"),
        ("組み込み|組込", "組込"),
        ("文字列|文字の並び", "文字列"),
        ("メンバ[ー]?", "メンバー"),
        ("列挙|一覧", "一覧"),
        ("起こった|発生した", "発生"),
        ("ファイル名|ファイルの名前", "ファイル名"),
    )
]


def grams(text):
    text = DROP.sub("", unicodedata.normalize("NFKC", text).lower())
    for k, v in ALIASES:
        text = k.sub(v, text)
    output = set()
    for phrase in re.findall(r"[一-龥ぁ-んァ-ヶー々]+|[a-z0-9]+", text):
        if phrase.isascii():
            if len(phrase) > 2:
                output.add(phrase)
            continue
        output.update(phrase[i : i + k] for k in (2, 3) for i in range(len(phrase) - k + 1))
        output.update(re.findall(r"[一-龥]", phrase))
    return output


class Overlap:
    """An inverted index over the active product only."""

    def __init__(self, texts):
        self.size = len(texts)
        postings = defaultdict(list)
        for i, text in enumerate(texts):
            for term in grams(text):
                postings[term].append(i)
        self.postings = {
            k: (np.asarray(v, np.int32), math.log1p(self.size / len(v)) * min(len(k) ** 1.3, 6))
            for k, v in postings.items()
            if len(v) < self.size * 0.5
        }

    def scores(self, words):
        a = np.zeros(self.size, np.float32)
        total = 0.0
        for k in sorted(words):
            if k in self.postings:
                ids, weight = self.postings[k]
                total += weight
                a[ids] += weight
        return a / max(1, total)


class Attributes:
    def __init__(self, host, rows):
        self.host = host
        self.rules = COMPILED.get(host, [])
        self.mask = np.array(
            [[bool(regex.search(row["url"].lower())) for _, regex in self.rules] for row in rows], dtype=np.int8
        )
        self.fixed = np.array([self.static(row) for row in rows], dtype=np.float32)

    def static(self, row):
        url = row["url"].lower().rstrip("/")
        leaf = url.rsplit("/", 1)[-1]
        return [
            leaf == "index.html" or leaf == "genindex.html",
            "intrinsics" in url or "/arch/" in url or "nightly-only" in row["summary"],
            "recarray" in leaf,
            "masktype" in leaf,
            "chararray" in leaf,
            "strings" in leaf,
            "lowlevel" in leaf,
            "/ops/" in url or "/collections/" in url,
            "/cli/" in url or "/generated/" in url,
            len(row["summary"]) / 500,
            row["title"] == "Redirection",
            bool(row.get("creator")),
            bool(row.get("example")),
            "nightly-only" in row["summary"],
            "deprecated" in row["summary"].lower(),
            "/os/" in url or "/arch/" in url,
            leaf.startswith("fn."),
            leaf.startswith("trait."),
            leaf.startswith("struct."),
            leaf.startswith("numpy.") and leaf.count(".") == 2,
            "maskedarray" in leaf,
            "masked_array" in leaf,
            "/reference/cli/" in url,
            leaf.endswith("_event"),
            len(leaf) / 50,
            url.count("/") / 10,
        ]

    def match(self, query, indices):
        flags = np.array([bool(regex.search(query)) for regex, _ in self.rules])
        x = self.mask[indices]
        yes = x[:, flags].sum(axis=1)
        missing = flags.sum() - yes
        other = x.sum(axis=1) - yes
        core = (
            slice(0, 6)
            if self.host == "numpy.org"
            else slice(0, 4)
            if self.host == "doc.rust-lang.org"
            else slice(0, 1)
        )
        must = flags[core]
        key = (x[:, core] * must).sum(axis=1)
        diff = (x[:, core] != must).sum(axis=1)
        slots = np.zeros((len(indices), max(map(len, COMPILED.values()))), np.float32)
        slots[:, : x.shape[1]] = np.where(flags, x * 2 - 1, 0)
        return np.column_stack(
            [yes, missing, other, yes / np.maximum(1, other + yes + missing), key, diff, self.fixed[indices], slots]
        )
