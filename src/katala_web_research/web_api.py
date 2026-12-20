"""Operation names for Japanese questions about browser and array APIs."""

import re
import unicodedata

from .intent import positive_text

_NUMPY = """
linalg.pinv ムーア.*ペンローズ|擬似逆|疑似逆|一般化逆
reshape 変形|(?:次元|行列|形状).*(?:作り直|形を変え|整形)|行優先|列優先
fft.ifft 逆フーリエ|フーリエ.*逆変換
fft.rfft 実数.*フーリエ
fft.fftfreq フーリエ.*周波数|周波数ビン
diff (?:隣接|隣り合う|隣同士).*(?:引き算|差を取)|階差
cumprod 累積積|累積乗算|累積.*掛け
cumsum 累計|累積(?:和|合計)|順に足し
argmax 最大.*(?:場所|何行|何番|位置|添字|番号|インデックス|何列)|一番大き.*(?:位置|番号|添字)
argmin 最小.*(?:場所|何行|何番|位置|添字|番号|インデックス|何列)|一番小さ.*(?:位置|番号|添字)
std 標準偏差|標準へんさ
mean 算術平均|相加平均
prod 全要素.*(?:積を|掛け)|総乗
quantile 四分位|分位点
max 最大(?:を|の値|$)|一番大きい値
min 最小(?:を|の値|$)|一番小さい値
sum 和を求め|足し合わせ|和$
meshgrid 格子.*座標|座標.*格子|直積.*座標
linalg.qr 直交.*(?:上三角|三角行列)|(?:行列|正規直交).*qr
searchsorted 二分探索|(?:整列済|ソート済|昇順).*挿入
argwhere (?:ゼロ以外|非ゼロ|0以外|条件).*(?:一行|1行|座標|行ごと)
linalg.cond 条件数|条件の悪さ
linalg.slogdet 行列式.*(?:対数|符号)|対数行列式
linalg.eigh (?:対称|エルミート).*固有
linalg.eigvals 固有値.*(?:だけ|のみ)
linalg.matrix_power 行列.*(?:累乗|べき乗)
linalg.cholesky コレスキー|cholesky
linalg.tensorsolve テンソル.*連立
ravel_multi_index (?:座標|多次元.*(?:添字|インデックス)).*(?:一次元|1次元|平坦|フラット|線形)
unravel_index (?:平坦|フラット|一次元|1次元|線形).*(?:座標|多次元|行と列)
ediff1d (?:一次元|1次元|平坦|フラット).*(?:差分|隣接差|隣.*差)|隣接差.*(?:先頭|末尾)
tril (?:対角.*上|上側.*三角|上三角).*(?:ゼロ|0に|消す|除外)|対角.*下.*(?:残|取り出)
triu (?:対角.*下|下側.*三角|下三角).*(?:ゼロ|0に|消す|除外)|対角.*上.*(?:残|取り出)
array_split 等分.*(?:できな|割り切れな)|不均等|余り.*分割|分割.*余り
ravel (?:コピーせず|コピーしな|ビュー).*(?:平坦|一次元|1次元)|(?:平坦|一次元|1次元).*(?:ビュー|コピーせず)
flatten (?:平坦|一次元|1次元).*コピー|コピー.*(?:平坦|一次元|1次元)
linspace (?:終点|端点|両端).*(?:含めず|除い|除外).*(?:点数|個|等間隔)|等間隔.*(?:終点|端点)
geomspace 等比|幾何数列
logspace 対数.*(?:間隔|目盛)
genfromtxt (?:欠損|空欄).*(?:csv|テキスト|読む|読み込)|(?:csv|テキスト).*(?:欠損|空欄)
savez_compressed 圧縮.*保存|圧縮.*アーカイブ
load (?:npy|npz|バイナリ).*(?:復元|読み込)
empty_like 同じ形.*(?:未初期化|初期化せず)
full_like 同じ形.*(?:指定値|任意の値|定数)
argwhere (?:真|非ゼロ|0でない).*(?:座標|行と列)
flatnonzero (?:非ゼロ|ゼロでない|0でない).*(?:平坦|一次元|1次元)
argsort (?:整列|昇順|降順).*(?:位置|添字|インデックス)
unique (?:異なる値|一意|重複).*(?:出現回数|個数|頻度)
setxor1d 対称差|片方だけ|どちらか一方
isfinite (?:無限大|nan).*(?:両方|いずれも|どちらも).*(?:除外|除く|でない)
random.choice 復元抽出|重複なし.*(?:選|抽出)|無作為抽出
random.permutation ランダム.*(?:順列|並べ替え)|無作為.*並べ替え
linalg.lstsq 最小二乗|最小2乗
nan_to_num (?:nan|無限大|無限値).*(?:置換|置き換|埋め|有限値に)
tile (?:配列全体|行列全体|縦横|縦と横).*(?:繰り返|反復|複数回|並べ|敷き詰)
repeat (?:各要素|要素ごと|個々の要素).*(?:繰り返|複製|反復)
broadcast_to 形状.*(?:ブロードキャスト|拡張)|ブロードキャスト.*形状
take_along_axis 軸.*(?:インデックス|添字).*取り出
argpartition 上位.*(?:インデックス|添字)|部分.*ソート.*位置
pad パディング|両端.*(?:追加|埋)|周囲.*埋
flip 軸.*(?:逆順|反転)
fliplr 左右.*反転
flipud 上下.*反転
allclose (?:全|まとめ).*(?:誤差|近似)|誤差.*(?:全|まとめ)
array_equal 形状.*(?:等し|一致)|完全.*一致
diff 隣.*差
gradient 勾配
interp 線形補間
digitize ビン.*番号
histogram ヒストグラム
repeat 各要素.*繰り返
tile 配列.*敷き詰め
roll 循環|ずらし
take 添字.*取り出
squeeze 長さ(?:が|の)?1.*(?:軸|次元).*除
expand_dims (?:軸|次元).*追加
split 等分
array_split 均等.*分けられない
einsum アインシュタイン
meshgrid 格子点
loadtxt テキスト.*読み
savetxt テキスト.*保存

ones_like 同じ形.*(?:全要素|全部).*1
ones 全要素.*(?:1|一)|1.*埋めた配列
zeros 全要素.*(?:0|ゼロ)
full 全要素.*同じ|指定値.*初期化
linspace 両端.*(?:含|等間隔)
arange 終点.*(?:含ま|除く)
where 条件.*(?:二つ|2つ|どちら)
any 一つでも.*真
all すべて.*真|全要素.*真
transpose 行.*列.*入れ替
concatenate 既存.*軸.*(?:連結|結合)
stack 軸.*(?:増や|作っ).*結合
repeat 各要素.*繰り返
tile 配列全体.*繰り返
flip 順序.*反転
round 四捨五入|小数.*丸め
isclose 許容誤差.*判定
linspace 等間隔.*個
random.integers 乱数.*整数|整数.*乱数

vstack 縦.*積|行として.*重ね
hstack 横.*積|列として.*重ね
column_stack 列として.*結合
dstack 奥行
split 配列.*分割
concatenate 軸.*連結
intersect1d 共通部分
isclose 誤差.*一致
trunc 小数部.*切り捨て
count_nonzero 非ゼロ.*数|ゼロ.*個数
searchsorted 挿入位置|挿入.*添字
argwhere 条件.*座標
unravel_index 多次元.*添字|多次元.*インデックス
take 添字.*取り出|添字.*選択
delete 行.*削除|列.*削除
insert 行.*挿入|列.*挿入
append 末尾.*追加
roll 循環|シフト
rot90 90度|回転
triu 上三角
tril 下三角
trace 対角.*和
diagonal 対角.*取り出
isinf 無限大
sign 符号
absolute 絶対値
round 丸め|四捨五入
floor 切り捨て
ceil 切り上げ
power べき乗
sqrt 平方根
prod 総積
ptp 最大.*最小.*差
argpartition 上位.*添字
intersect1d 共通要素
setdiff1d 差集合
union1d 和集合
isin 含まれ
diff 隣.*差
dstack 深さ.*結合
moveaxis 軸.*移動
broadcast_to ブロードキャスト.*形状
vectorize 関数.*ベクトル化
frombuffer バッファ
savetxt テキスト.*保存|csv.*保存
savez 複数.*保存
random.default_rng 乱数.*初期|乱数.*シード
linalg.matrix_rank 行列.*ランク|階数
linalg.qr qr分解

argsort ソート.*(?:順序|添字|番号|インデックス)|並べ替え.*インデックス
sort ソート|昇順|降順
isclose 許容誤差|誤差.*比較|近いか
allclose 全.*(?:近い|許容誤差|誤差)
array_equal 完全一致|同じ形.*同じ値
isnan nan.*(?:検出|調べ|判定)|欠損.*判定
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
matmul 行列積|行列.*掛け
dot 内積
cross 外積
einsum アインシュタイン
fft.fft フーリエ
eye 単位行列|対角.*(?:1|一)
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
join 配列.*(?:(?:文字列に|区切り).*(?:連結|結合|まとめ)|(?:連結|結合|まとめ).*文字列に)
concat 配列.*(?:連結|くっつけ|つなぎ合わ|結合し)|(?:複数|二つ|2つ).*配列.*まとめ
getelementsbyclassname クラス.*(?:全て|すべて|複数|追随|一覧|一括)
submit フォーム.*(?:直接|(?:検証|バリデーション)(?:せず|しない|を省|なし)).*送信
requestsubmit (?:検証|バリデーション|ボタン).*フォーム.*送信|フォーム.*(?:検証|バリデーション).*送信
reportvalidity (?:検証|入力).*エラー.*(?:ブラウザ|表示)|ブラウザ.*入力.*エラー.*表示
checkvalidity フォーム.*(?:有効|妥当|正しい|検証結果)
removeattribute 属性.*(?:取り除|削除|消す|外す)
hasattribute 属性.*(?:付いている|持っている)
replacewith 要素.*(?:他の|別の|新しい)要素.*(?:置き換|交換|置換)
getselection 選択中.*(?:文字列|テキスト)|範囲選択.*取得
addeventlistener イベント.*(?:一度だけ|1回だけ|登録|捕捉)
stoppropagation 親.*(?:伝播|伝搬|バブリング).*止
insertadjacenthtml html.*(?:挿入|差し込)|(?:直前|直後|隣接).*html
queuemicrotask マイクロタスク|microtask
domcontentloaded html.*解析.*(?:完了|終わ)|画像.*待たず.*(?:dom|html)
create プロトタイプ.*(?:ない|なし|null|持たず)|指定.*プロトタイプ.*生成
indexof 最初.*(?:出現|現れ).*(?:添字|位置|インデックス)|値.*最初の(?:添字|インデックス)
copywithin (?:同じ配列|配列内|配列自身).*(?:コピー|複製)|(?:コピー|複製).*同じ配列
fromcodepoint コードポイント(?:から|を文字|の列から)|符号位置から
codepointat コードポイント|符号位置
fromcharcode (?:文字コード|コード単位).*文字列.*(?:生成|変換|作)
charcodeat 文字コード.*(?:取得|調べ)|utf-16.*コード単位
is (?:正|プラス).*?(?:負|マイナス).*(?:ゼロ|0).*(?:区別|比較)|nan同士.*(?:比較|等し)
issafeinteger 安全.*整数|整数.*安全
toggleattribute 属性.*(?:切り替|切替|反転|トグル|付け外し)
normalize テキストノード.*(?:まとめ|結合|統合)|空のテキストノード
createdocumentfragment (?:要素|ノード).*(?:一時的|まとめて).*追加|文書断片.*(?:作成|生成)
replacechildren (?:子要素|子ノード).*(?:一括|まとめて|全て|すべて).*(?:置換|置き換|入れ替|削除)
matchmedia メディアクエリ|画面幅.*(?:一致|監視|条件)
getattribute (?:属性値|属性の値).*(?:取得|読み出|調べ)
hasattribute 属性.*(?:あるか|存在|有無|持つか)
queryselectorall (?:全て|すべて|複数).*セレクタ|セレクタ.*(?:全|複数|一覧)
queryselector セレクタ.*(?:最初|先頭|一つだけ|1件)
closest 祖先.*(?:セレクタ|探|取得|最も近)|最も近い親
composedpath イベント.*(?:伝播経路|伝搬経路|経路を取得)
stopimmediatepropagation (?:同じ|同一).*リスナー.*(?:止め|停止|防ぐ)
getownpropertynames 列挙不可.*(?:名前|キー)|列挙できない.*(?:一覧|名前)
getownpropertydescriptor プロパティ.*(?:記述子|属性を取得)
defineproperties 複数.*プロパティ.*(?:定義|追加)
preventextensions (?:プロパティ.*追加だけ|拡張).*(?:禁止|防ぐ|できなく)
seal (?:追加.*削除|削除.*追加).*(?:禁止|防ぐ|不可)
hasown (?:継承|プロトタイプ).*(?:除外|含めない|含まない)|自身.*持つ.*プロパティ
groupby (?:配列|要素).*(?:グループ化|分類)
allsettled (?:成功|失敗).*かかわらず.*待|全.*(?:成功と失敗|成功も失敗も)
any (?:どれか|いずれか|一つでも).*成功
race (?:成功|失敗).*かかわらず.*最初|最も早く.*決着
abortsignal (?:タイムアウト|時間切れ).*(?:シグナル|中止)|複数.*中止シグナル
revokeobjecturl (?:blob|オブジェクトurl).*(?:解放|破棄|無効)
trim (?:両端|前後|先頭と末尾).*空白
replaceall (?:一致|出現).*(?:全て|すべて).*(?:置き換|置換)
lastindexof (?:末尾|後ろ)から.*(?:位置|インデックス).*検索
splice (?:途中|指定位置|指定した位置|要素).*(?:挿入|差し込)|(?:要素|配列).*削除.*(?:追加|挿入)
trimstart (?:先頭|左端|左側).*空白.*(?:削|除|消|落|取り)|空白.*先頭だけ
trimend (?:末尾|右端|右側).*空白.*(?:削|除|消|落|取り)|空白.*末尾だけ
findlastindex (?:末尾から|後ろから|最後).*(?:インデックス|添字|位置)
findlast (?:末尾から|後ろから).*(?:条件|検索|探す)|条件.*最後の値
isinteger 整数(?:か|である|を判定)|整数.*(?:判定|調べ)
defineproperty (?:書き換え|書き込み|列挙|上書き).*(?:不可|禁止|できない).*プロパティ|プロパティ.*(?:書き込み不可|列挙不可)
cancelanimationframe (?:描画|フレーム|アニメーション|requestanimationframe).*(?:取消|取り消|キャンセル|中止)
clearinterval 定期.*(?:止め|解除|中止)|繰り返し.*タイマー.*解除
cleartimeout (?:settimeout|タイマー|遅延実行).*(?:キャンセル|取り消|解除)
hasown 自身.*プロパティ|継承.*除|所有.*プロパティ
endswith 末尾.*(?:判定|拡張子|一致)|指定.*終わ
startswith 先頭.*(?:判定|一致)|指定.*始ま
scrollintoview (?:要素|見える位置).*スクロール
clonenode (?:ノード|子孫|子要素).*(?:複製|コピー)
pop (?:末尾|最後).*(?:取り除|削除|取り出)
shift (?:先頭|最初).*(?:取り除|削除|取り出)
unshift 先頭.*(?:追加|挿入)
push 末尾.*(?:追加|挿入)
at 負.*(?:添字|インデックス)|後ろから
fill 同じ値.*埋
flatmap (?:変換|処理).*平坦
findlast 最後.*条件|条件.*最後
padstart 先頭.*埋|ゼロ埋め
padend 末尾.*埋
normalize 正規化
matchall 正規表現.*(?:全|すべて)
fromentries ペア.*オブジェクト
entries キー.*値.*(?:組|ペア)
freeze 凍結|変更不可
getprototypeof プロトタイプ.*取得
removeeventlistener リスナ.*(?:削除|解除)
dispatchevent イベント.*(?:発火|送出)
stopimmediatepropagation 同じ要素.*リスナ
getcomputedstyle 計算済み|適用.*スタイル
classlist クラス.*(?:付|外|切り替|追加)
dataset カスタムデータ|data-属性
textcontent テキスト.*(?:取得|置き換)
insertadjacenthtml html.*挿入
contains 子孫.*判定
matches セレクタ.*一致
documentfragment 断片|フラグメント
createobjecturl 一時.*url|blob.*url
abortcontroller 通信.*中止|リクエスト.*キャンセル
sendbeacon 離脱.*送信
visibilitychange タブ.*非表示

shift (?:先頭|最初の要素).*(?:取り出|取り除|削除)
unshift (?:先頭|最初).*(?:追加|挿入)
pop (?:末尾|最後の要素).*(?:取り出|取り除|削除)
push (?:末尾|最後).*(?:追加|挿入).*配列
repeat 文字列.*(?:回数|回繰り返|繰り返し|繰り返す)
values キー.*(?:含めず|除).*値|値だけ.*(?:配列|取得)
remove (?:dom|要素|ノード).*(?:取り除|取り外|自身.*削除)
clearinterval (?:繰り返し|setinterval).*(?:止|停止|解除|終了|取り消)
cleartimeout (?:settimeout|タイマー).*(?:止|解除|取り消|キャンセル)
replaceall (?:全て|すべて|一括).*(?:置換|置き換)
appendchild 子要素.*末尾|子要素.*追加
contains (?:要素|ノード).*子孫
matches 要素.*セレクタ.*(?:判定|合致)
closest 親.*(?:たど|検索)
preventdefault 既定.*(?:止|阻止)|フォーム.*送信.*防
stopimmediatepropagation 同じ要素.*(?:止|伝播)
dispatchevent イベント.*手動
requestanimationframe 次.*描画
cancelanimationframe アニメーション.*(?:取り消|キャンセル)
location ページ.*(?:遷移|移動)
reload ページ.*再読み込み
flatmap 変換.*平坦
filter 条件.*(?:残す|残した|取り出)
reduce 配列.*(?:総和|単一の値)
some 少なくとも一つ|一つでも
every 全要素.*条件
from イテラブル.*配列|反復可能.*配列
hasown 所有.*プロパティ|継承.*含めず
assign オブジェクト.*(?:結合|マージ)
split 区切り.*分割
trim 両端.*取り除
tolowercase 小文字.*変換
touppercase 大文字.*変換
charat 指定位置.*文字
match 正規表現.*一致
test 正規表現.*判定
isfinite 有限.*判定
isnan 数値.*ない.*判定
getitem ストレージ.*(?:取り出|読み込)
setitem ストレージ.*(?:保存|書き込)
removeitem ストレージ.*削除

finally 後処理|成功.*失敗.*共通|必ず実行
catch 例外.*捕|失敗.*処理
then 成功.*処理
resolve 解決済み
reject 拒否された
appendchild 親.*最後|末尾.*移動
insertbefore 前に挿入
replacechild 子.*置き換
setattribute 属性.*(?:設定|変更|追加)
getattribute 属性.*(?:取得|読み)
removeattribute 属性.*削除
hasattribute 属性.*(?:持|存在)
cleartimeout タイマー.*取り消|settimeout.*取り消
join 区切り.*連結
flatmap 平坦.*変換
findlast 末尾.*検索
indexof 添字.*検索
getelementsbyclassname クラス名.*要素
getelementsbytagname タグ名.*取得
toggle クラス.*切り替
scrollby 相対.*スクロール
scrollintoview スクロール.*要素
addeventlistener 一度だけ.*イベント|イベント.*一度だけ
target イベント.*発生元
currenttarget ハンドラ.*登録.*要素
gettime ミリ秒.*取得
toisostring iso.*形式
format ロケール
btoa base64.*エンコード
atob base64.*デコード
at 負の添字|負のインデックス|末尾から数
getcomputedstyle 適用.*スタイル|計算済み|計算後のスタイル
scrollintoview スクロール.*表示|表示領域.*スクロール
scrollto スクロール.*位置
matchall 正規表現.*全|すべてのマッチ
reverse 逆順|反転
indexof 最初.*出現|位置.*検索
lastindexof 最後.*出現
findlastindex 最後.*インデックス
findlast 最後.*条件|条件.*最後
flatmap 平坦.*変換|変換.*平坦
reduceright 右.*畳み
from 配列風|配列のような|配列に変換
assign 浅いコピー|プロパティ.*コピー
defineproperty プロパティ.*定義
getprototypeof プロトタイプ.*取得
seal 封印
searchparams url.*検索パラメータ
decodeuricomponent デコード
encodeuricomponent パーセントエンコード|url.*エンコード
parseint 整数.*変換|基数
parsefloat 浮動小数点
tofixed 小数点.*桁
random 乱数
now 経過時間|高精度.*時刻
requestfullscreen 全画面|フルスクリーン
fetch http.*リクエスト|サーバーから取得
postmessage ウィンドウ間|別のウィンドウ
dispatchevent イベント.*発火|イベント.*送出
customevent カスタムイベント
appendchild 子ノード.*追加
removechild 子ノード.*削除
clonenode ノード.*複製
textcontent テキスト.*取得|テキスト.*設定
innerhtml html.*挿入
keydown キー.*押
domcontentloaded 読み込み.*完了|構築.*完了
visibilitychange タブ.*非表示|ページ.*非表示
clearinterval 定期.*停止|繰り返し.*停止
randomuuid uuid
getusermedia カメラ|マイク(?!ロタスク)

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
sort 昇順|降順|並べ替え|ソート
datetimeformat 和暦|日付.*書式
numberformat 桁区切り|通貨
isarray 配列かどうか
isnan 非数
floor 切り捨て
ceil 切り上げ
round 四捨五入
"""


def _compile(spec: str) -> list[tuple[str, re.Pattern[str]]]:
    return [
        (name, re.compile(pattern))
        for name, pattern in (line.split() for line in spec.strip().splitlines() if line.strip())
    ]


_TABLES = {"numpy": _compile(_NUMPY), "web": _compile(_WEB)}


# The copying methods share their operation with a mutating counterpart.
_COPY_METHODS = {"sort": "tosorted", "reverse": "toreversed", "splice": "tospliced"}
_COPY_INTENT = re.compile(
    "(?:変更|破壊|上書き|更新)(?:せず|しな|せぬ)|(?:変え|壊さ|触ら|書き換え)(?:ず|ない|なく)"
    "|非破壊|(?:維持し|保持し|残し)たまま|元.*そのまま|新し[いく].*配列|コピー(?!せず|しな)|複製"
)
_ARRAY_ACTIONS = re.compile("逆順|反転|ソート|並べ替え|挿入|削除|置換|コピー|複製|変更|更新|上書き|破壊")
_IN_PLACE = re.compile("その場で|(?<!非)破壊的に|直接(?:変更|更新|並べ替|ソート)|コピー(?:せず|しない)")
_SINGLE_REPLACEMENT = re.compile("(?:要素|添字|インデックス|位置).*(?:差し替|置き換|置換|入れ替|変更する)")


# Axis direction is the axis being partitioned, not the shape of each piece.
_AXES = (
    ("v", re.compile("行方向|縦方向|上下に|垂直方向|行ごと|行単位")),
    ("h", re.compile("列方向|横方向|左右に|水平方向|列ごと|列単位")),
    ("d", re.compile("奥行|深さ方向|第3軸|3番目の軸")),
)
_PARTIAL = re.compile("ソート(?:せず|しな)|並べ替え(?:ず|ない)|部分ソート|全体.*整列せず")
_ORDER = re.compile("上位|下位|大きい方|小さい方|最大の|最小の|番目")
_POSITION = re.compile("添字|位置|インデックス|番号")
_MISSING = re.compile("nan|欠損|欠測|非数")
_KEEP_MISSING = re.compile("無視しな|無視せず|除外しな|除外せず|除かず|除かない|含めたまま|そのまま伝播")
_REDUCTIONS = frozenset("mean std var min max argmin argmax sum prod median quantile percentile cumsum cumprod".split())
_NUMPY_OPERATIONS = re.compile("ソート|整列|分割|結合|連結|転置|変形|反転|除外|置換")


def _numpy_terms(text: str) -> list[str]:
    """Compose an operation with its axis, selection type and missing-value policy."""
    partial = _PARTIAL.search(text) and _ORDER.search(text)
    keep_missing = _KEEP_MISSING.search(text)
    text = positive_text(text, _NUMPY_OPERATIONS)
    matches = [name for name, pattern in _TABLES["numpy"] if pattern.search(text)]
    if partial:
        matches.insert(0, "argpartition" if _POSITION.search(text) else "partition")
    elif not re.search("不均等|等分できな|割り切れな", text):
        split = re.search("分割|分け|切り分|等分|分離", text)
        stack = re.search("連結|結合|積み重|つなげ|繋げ", text)
        if bool(split) != bool(stack):
            for prefix, pattern in _AXES:
                if pattern.search(text):
                    matches.insert(0, prefix + ("split" if split else "stack"))
                    break
    # The index and its value are different outputs, including NaN-aware variants.
    matches = [name for name in matches if name not in {"min", "max"} or "arg" + name not in matches]
    if _MISSING.search(text) and not keep_missing and "nan_to_num" not in matches:
        matches = ["nan" + name if name in _REDUCTIONS else name for name in matches]
    return list(dict.fromkeys(matches))[:3]


def api_terms(key: str, query: str) -> list[str]:
    table = _TABLES.get("web" if key in {"mdn", "javascript", "ブラウザ"} else key)
    if not table:
        return []
    text = unicodedata.normalize("NFKC", query).lower()
    if key == "numpy":
        return _numpy_terms(text)
    # Do not propagate an unrelated DOM constraint to a later array operation.
    clauses = re.split(r"[。;!?]|(?:属性|ノード|要素の色)[^、,]*[、,]", text)
    scope = next((c for c in reversed(clauses) if _ARRAY_ACTIONS.search(c) or _COPY_INTENT.search(c)), "")
    copying = bool(_COPY_INTENT.search(scope) and not _IN_PLACE.search(scope))
    text = positive_text(text, _ARRAY_ACTIONS)
    matches = [name for name, pattern in table if pattern.search(text)]
    if copying:
        matches = [_COPY_METHODS.get(name, name) for name in matches]
        array = re.search("配列|array|添字|インデックス", text)
        if array and _SINGLE_REPLACEMENT.search(text) and "copywithin" not in matches:
            matches.insert(0, "with")
    return list(dict.fromkeys(matches))[:3]
