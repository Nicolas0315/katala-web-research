"""Operation names for Japanese questions about browser and array APIs."""

import re
import unicodedata

_NUMPY = """
argmax 最大.*(?:位置|添字|番号|インデックス|何列|何番)
argmin 最小.*(?:位置|添字|番号|インデックス|何列|何番)
argsort ソート.*(?:順序|添字|番号|インデックス)|並べ替え.*インデックス
sort ソート|昇順|降順
isclose 許容誤差|誤差.*比較|近いか
allclose 全.*(?:近い|許容誤差|誤差)
array_equal 完全一致|同じ形.*同じ値
isnan nan.*(?:検出|調べ|判定)|欠損.*判定
nanmean (?:nan|欠損).*平均
nan_to_num nan.*(?:置換|置き換|埋め)
isfinite 有限
nonzero 非ゼロ|ゼロでない
where 条件.*(?:選|置|切り替|抽出|満た)|真偽.*選
clip 上限|下限|クリップ|範囲.*収め
unique 重複|一意|ユニーク
bincount 出現回数|頻度
percentile パーセンタイル|百分位
quantile 分位
median 中央値
std 標準偏差
var (?<!共)分散
average 重み.*平均|加重平均
mean 平均
cumsum 累積和|累積合計
cumprod 累積積
sum 合計|総和
max 最大値
min 最小値
corrcoef 相関係数
cov 共分散
histogram ヒストグラム
linalg.norm ノルム|ベクトルの長さ
linalg.solve 連立
linalg.inv 逆行列
linalg.det 行列式
linalg.svd 特異値
linalg.eig 固有値|固有ベクトル
linalg.lstsq 最小二乗
matmul 行列積|行列.*掛け
dot 内積
cross 外積
einsum アインシュタイン
fft.fft フーリエ
eye 単位行列
diag 対角
zeros_like 同じ形.*(?:ゼロ|0)
ones_like 同じ形.*(?:すべて|全部|全て).*1
zeros ゼロ埋め|(?:ゼロ|0).*配列|配列.*(?:ゼロ|0で埋)
ones (?:全部|すべて|全て).*1|1で埋
full 指定.*値.*埋|同じ値
empty 初期化せず|未初期化
linspace 等間隔|等分|等しい間隔
arange 刻み|等差|連番
logspace 対数.*間隔
meshgrid 格子
reshape 形状.*変|形を変|次元.*変換
transpose 転置|軸.*順
swapaxes 軸.*入れ替
expand_dims 軸.*追加|次元.*増
squeeze 長さ1|次元.*削除|軸.*取り除
ravel 平坦|一次元|1次元
flatten 平坦|一次元|1次元
vstack 縦.*(?:結合|連結|積)
hstack 横.*(?:結合|連結|並)
stack 新し.*軸|積み重
concatenate 連結|結合
split 分割
repeat 要素.*繰り返
tile 配列.*繰り返
flip 反転
pad パディング|縁
astype 型.*変換
genfromtxt 欠損.*読み
loadtxt テキスト|csv
save バイナリ.*保存
random.default_rng 乱数.*生成|乱数.*シード
random.choice サンプリング|無作為|ランダム.*選
"""
_WEB = """
writetext クリップボード.*(?:書|コピー|送)
readtext クリップボード.*(?:読|取得|貼)
setinterval 一定間隔|定期的|秒ごと|秒毎
cleartimeout タイマー.*(?:止|解除|キャンセル)
settimeout 秒後|遅延.*実行|一定時間後
requestanimationframe 再描画|次のフレーム
intersectionobserver 交差|画面内|ビューポート.*入
mutationobserver dom.*(?:変化|変更).*監視
resizeobserver サイズ.*監視
abortcontroller (?:リクエスト|通信|fetch).*(?:中止|キャンセル|中断)
preventdefault デフォルト.*(?:止|無効)|既定.*動作
stoppropagation 伝播|伝搬|バブリング
removeeventlistener リスナ.*(?:解除|削除)
addeventlistener イベント.*(?:登録|監視|検知)
createelement (?:タグ|要素).*(?:作|生成)
classlist クラス.*(?:追加|切り替|削除|付け)
queryselectorall セレクタ.*(?:全|複数|一覧)
queryselector セレクタ.*(?:取得|探|検索|一致)
getelementbyid id.*要素
closest 祖先|最も近い親
getboundingclientrect 要素.*(?:座標|位置)
dataset データ属性|data-
localstorage 永続|閉じても
sessionstorage タブ.*保存
urlsearchparams クエリ文字列|クエリパラメータ
formdata フォーム.*送信
getcurrentposition 現在位置|位置情報
structuredclone 深いコピー|ディープコピー|深く複製
fromentries (?:ペア|組|キーと値).*オブジェクト
entries オブジェクト.*(?:ペア|キーと値)
keys キー.*(?:一覧|配列|取得)
values オブジェクト.*値.*(?:配列|一覧)
hasown 自身のプロパティ|独自プロパティ
freeze 凍結
stringify json.*文字列.*変換|シリアライズ
parse json.*(?:解析|パース|オブジェクト)
allsettled 成否|成功.*失敗|失敗.*全
any 最初.*成功
race 最初.*(?:完了|決着|失敗)
all 並列.*待|全部.*待
padstart ゼロ埋め|先頭.*埋|桁.*そろ
padend 末尾.*埋
trim 前後.*空白|両端.*空白
startswith 前方一致|始まる
endswith 後方一致|終わるか
replaceall 全.*置換|すべて.*置き換
split 文字列.*分割|区切り.*配列
join 配列.*文字列.*(?:結合|連結)|区切り.*結合
splice 途中.*(?:削除|挿入)|削除.*挿入
slice 部分.*切り出|一部.*取り出
findindex 条件.*(?:インデックス|添字|位置)
find 条件.*最初|最初.*条件
every 全.*(?:条件|満た)
some 少なくとも|一つでも|1つでも
filter 条件.*抽出|絞り込
reduce 畳み込|集約|配列.*合計
flat 入れ子|平坦|ネスト.*配列
map 各要素.*変換
includes 含まれ
set 重複.*除
unshift 先頭.*追加
push 末尾.*追加
shift 先頭.*取り出
pop 末尾.*取り出
sort 昇順|降順|並べ替え
datetimeformat 和暦|日付.*書式
numberformat 桁区切り|通貨
isarray 配列かどうか
isnan 非数
floor 切り捨て
ceil 切り上げ
round 四捨五入
"""


def _compile(spec: str) -> list[tuple[str, re.Pattern[str]]]:
    return [(name, re.compile(pattern)) for name, pattern in (line.split() for line in spec.strip().splitlines())]


_TABLES = {"numpy": _compile(_NUMPY), "web": _compile(_WEB)}


def api_terms(key: str, query: str) -> list[str]:
    table = _TABLES.get("web" if key in {"mdn", "javascript", "ブラウザ"} else key)
    if not table:
        return []
    text = unicodedata.normalize("NFKC", query).lower()
    return [name for name, pattern in table if pattern.search(text)][:3]
