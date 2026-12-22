"""Local bilingual retrieval and bounded, source-diverse candidate selection."""

import json
import math
import re
import sqlite3
from collections import defaultdict
from contextlib import closing
from pathlib import Path
from urllib.parse import unquote

from . import focused
from .archive import Archive
from .japanese import LEXICON
from .models import SearchResult
from .purpose import LEX, tokens

# Domain-neutral concepts map to terms in the official text, not to specific pages.
VOCAB = """build ビルド 構築
history 履歴
trace 追跡 トレース
record 記録
export 書き出 エクスポート
import 取り込 インポート
checkpoint 再開ポイント 実行状態 チェックポイント
restore 復元 復旧
restart 再起動
pause 一時停止
resume 再開
enable 有効化
disable 無効化
mount マウント
attach 接続 接続先
detach 切り離
connect 接続
disconnect 切断
inspect 詳細
prune 不要 未使用
cache キャッシュ
manifest マニフェスト
registry レジストリ
push 送信 アップロード
pull ダウンロード 取得
publish 公開 配布
install 導入 インストール
uninstall アンインストール
upgrade 移行 バージョンアップ
authentication 認証
authorization 認可
permission 権限
credential 資格情報 認証情報
password パスワード
certificate 証明書
signature 署名
token トークン
session セッション
access アクセス
proxy プロキシ
redirect 転送 リダイレクト
limit 制限 上限
rate 頻度 レート
timeout タイムアウト
delay 遅延 遅らせ
duration 継続時間 所要時間
interval 間隔
status 状態 ステータス
state 状態
log ログ
debug デバッグ
diagnostic 診断
monitor 監視
metric 指標 メトリクス
resource 資源 リソース
cluster クラスタ
pod ポッド
label ラベル
storage ストレージ
disk ディスク
device デバイス 機器
driver ドライバ
kernel カーネル
boot 起動
module モジュール
hardware ハードウェア
interrupt 割り込み
schedule 予定 スケジュール
performance 性能 パフォーマンス
cpu プロセッサ
transaction トランザクション
database データベース
connection 接続
stream ストリーム 逐次
socket ソケット
queue 待ち行列 キュー
mail メール
patch パッチ
merge 統合 マージ
reference 参照
pack 圧縮
remote リモート 遠隔
local ローカル 手元
working 作業
tree ツリー 木構造
lock ロック 排他
signal シグナル
terminal 端末 ターミナル
environment 環境
argument 引数
parameter パラメータ
option オプション
command コマンド
parser 解析
encoding エンコード 文字コード
binary バイナリ 二進
format 書式 形式
compress 圧縮
archive アーカイブ
async 非同期
synchronous 同期
parallel 並列
recursive 再帰
temporary 一時
random 乱数 無作為
distribution 分布
probability 確率
sample 標本 サンプル
mean 平均
variance 分散
normal 正規
standard 標準
deviation 偏差
median 中央値
percentile 百分位
quantile 分位
sum 合計 総和
product 積
difference 差分
cumulative 累積
minimum 最小
maximum 最大
largest 最大
smallest 最小
negative 負の
positive 正の
zero ゼロ
complex 複素
imaginary 虚部
real 実数 実部
angle 角度 偏角
radians ラジアン
degrees 度数
round 丸め 四捨五入
decimal 小数
precision 精度
floating 浮動小数
power べき 累乗
root 平方根 根
logarithm 対数
exponential 指数
trigonometric 三角関数
polynomial 多項式
linear 線形
square 平方 二乗 正方
inverse 逆行列 逆数
determinant 行列式
eigenvalues 固有値
norm ノルム
vector ベクトル
diagonal 対角
transpose 転置
dimension 次元
shape 形状
rows 行方向
columns 列方向
vertical 縦方向 垂直
horizontal 横方向 水平
depth 奥行 深さ
reverse 逆順 反転
rotate 回転
mask マスク
range 範囲
indices 添字 インデックス
repeat 繰り返 反復
unique 重複 一意
boolean 真偽
condition 条件
logical 論理
bitwise ビット
equal 等し
absolute 絶対値
remainder 余り 剰余
axis 軸
sorted ソート済み
gradient 勾配
boundary 境界
event イベント
mouse マウス
keyboard キーボード
focus フォーカス
click クリック
pointer ポインタ
scroll スクロール
drag ドラッグ
screen 画面
layout レイアウト 配置
background 背景
foreground 前景
border 枠線 境界線
width 幅
height 高さ
margin 外側の余白 外余白
padding 内側の余白 内余白
spacing 間隔
alignment 揃え 整列
direction 方向 向き
offset ずら
opacity 透明度
shadow 影
animation アニメーション
transition 遷移
font フォント 書体
style スタイル
decoration 装飾
line 行
word 単語
wrap 折り返
overflow はみ出
cursor カーソル
zoom 拡大
video 動画
audio 音声
playback 再生
render 描画
component コンポーネント
dependency 依存
validation 検証
form フォーム
input 入力
output 出力
button ボタン
link リンク
download ダウンロード
upload アップロード
cookie クッキー
language 言語
timezone タイムゾーン
calendar 暦 カレンダー
week 曜日 週
month 月
holiday 休日 祝日
second 秒
hour 時間"""
WORDS = [line.split() for line in VOCAB.splitlines()]


def expand(query: str) -> set[str]:
    words = tokens(query)
    for key, aliases in (entry for group in LEX for entry in group.items()):
        if any(a in query for a in aliases):
            words.add(key)
    for key, *aliases in WORDS:
        if any(a in query for a in aliases):
            words.add(key)
    for label, translation in LEXICON.items():
        if label in query:
            words.update(translation.split())
    return {w for w in words if len(w) > 1}


def terms(text: str) -> set[str]:
    words = tokens(text)
    for w in re.findall("[a-z]{2,}", text.lower()):
        words.add(w)
        if w.endswith("s") and len(w) > 3:
            words.add(w[:-1])
    return words


def build(directory: Path) -> None:
    rows = json.loads((directory / "purpose.json").read_text())
    temp = directory / "concepts.tmp"
    with closing(sqlite3.connect(temp)) as db, db:
        db.execute("DROP TABLE IF EXISTS terms")
        db.execute("CREATE TABLE terms(term TEXT,url TEXT,weight REAL,PRIMARY KEY(term,url)) WITHOUT ROWID")
        for url, desc, *_ in rows:
            leaf = unquote(url.rstrip("/").split("/")[-1]).removesuffix(".html")
            labels = terms(leaf)
            leading = terms(desc[:110])
            db.executemany(
                "INSERT INTO terms VALUES (?,?,?)",
                ((w, url, 2.5 if w in labels else 1.35 if w in leading else 0.65) for w in terms(desc) | labels),
            )
    temp.replace(directory / "concepts.sqlite")


if __name__ == "__main__":
    import sys

    build(Path(sys.argv[1]))


def retrieve(db: Archive, directory: Path, query: str, prefix: str, *, paired: bool = False) -> list[SearchResult]:
    scores: dict[str, float] = defaultdict(float)
    path = (directory / "concepts.sqlite").resolve()
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as index:
        words = expand(query)
        if paired:
            objects, actions = focused.parse(query)
            if objects and actions:
                words.update(objects | actions)
                words.update(k for k, v in focused.ALIASES.items() if v in actions)
        for word in sorted(words)[:64]:
            rows = index.execute(
                "SELECT url,weight FROM terms WHERE term=? AND url>=? AND url<? LIMIT 401",
                (word, prefix, prefix[:-1] + "0"),
            ).fetchall()
            if len(rows) > 400:
                continue
            idf = math.log(1 + 100 / len(rows)) if rows else 0
            for url, weight in rows:
                scores[url] += weight * idf
    hits: list[SearchResult] = []
    for url in sorted(scores, key=lambda u: (-scores[u], u))[:24]:
        page = db.conn.execute("SELECT title,substr(content,1,360) FROM pages WHERE url=?", (url,)).fetchone()
        if page:
            hits.append(
                SearchResult(
                    title=page[0],
                    url=url,
                    snippet=page[1],
                    source="concept",
                    rank=len(hits) + 1,
                    metadata={"concept": scores[url]},
                )
            )
    return hits


# Fitted on historical candidates only. See scripts/p9/fit_pool.py.
WEIGHTS = [
    0.476291,
    0.104983,
    0.426836,
    -0.225185,
    -0.041427,
    0.086747,
    0.905594,
    0.095356,
    1.247478,
    1.672617,
    -1.038205,
    0.615597,
    -0.386194,
    -0.281442,
    -0.020252,
]


def select(hits: list[SearchResult], concepts: list[SearchResult], prefix: str, *, balanced: bool = False) -> bool:
    """Reserve source leaders before filling from the learned global ranking."""
    scoped = [h for h in hits if h.url.startswith(prefix)]
    if not scoped:
        return False
    lexical = {h.url: h.metadata["concept"] for h in concepts}
    pool = {h.url: h for h in scoped[:24]}
    sources: dict[str, list[tuple[int, int]]] = defaultdict(list)
    for i, h in enumerate(scoped):
        for name, rank in h.metadata.get("engine_ranks", {}).items():
            sources[name].append((rank, i))
    if balanced:
        # Reserve deeper semantic matches before round-robin fill.
        for route, depth in (("ruri", 20), ("tasks", 12), ("chunks", 10), ("semantic", 8)):
            for _, i in sorted(sources.get(route, []))[:depth]:
                if len(pool) >= 56:
                    break
                pool[scoped[i].url] = scoped[i]
    buckets = [sorted(sources[name]) for name in sorted(sources)]
    for pos in range(6):
        for bucket in buckets:
            if pos < len(bucket) and len(pool) < 64:
                h = scoped[bucket[pos][1]]
                pool[h.url] = h
    for h in scoped:
        if len(pool) >= 64:
            break
        pool[h.url] = h
    for i, h in enumerate(pool.values(), 1):
        h.metadata["pool_rank"] = i
        value = lexical.get(h.url, 0)
        h.metadata["concept"] = round(value, 4)
        h.metadata["pool_input_score"] = h.score
        prediction = sum(a * b for a, b in zip(WEIGHTS, features(h.score, h.metadata), strict=True))
        h.score = 0.5 * (h.score + min(24, 1.4 * value)) + 2.5 * prediction
    selected = sorted(pool.values(), key=lambda h: -h.score)
    hits[:] = selected + [h for h in hits if h.url not in pool]
    for i, h in enumerate(hits, 1):
        h.rank = i
    uncertain = len(selected) > 1 and selected[0].score - selected[1].score < 2.0
    for rank, h in enumerate(selected, 1):
        h.metadata.update(pool_size=len(pool), cpu_rank=rank, gpu_requested=uncertain)
    return uncertain


def features(score: float, metadata: dict) -> list[float]:
    ranks = metadata["engine_ranks"]
    return [
        score / 10,
        metadata.get("concept", 0) / 10,
        metadata.get("pairwise_score", 0) / 5,
        metadata.get("purpose_score", 0) / 4,
        metadata.get("cli_score", 0),
        len(ranks) / 4,
        *[
            1 / math.sqrt(ranks[k]) if k in ranks else 0
            for k in ("semantic", "concept", "sparse", "ruri", "archive", "rustxng", "definition", "identifier", "cli")
        ],
    ]
