"""Product-specific technical terminology for implicit API and operation queries."""

import re

from .web_api import api_terms

_RULES = {
    "mdn": """
replaceall 全置換|一括置換|すべて置換|全て置換
replace 置換|置き換
nullish_coalescing null.*undefined|ヌル合体|null合体
optional_chaining オプショナル|安全.*アクセス
closest 祖先|最も近い
matchmedia メディアクエリ
flat 平坦|多重配列|フラット
queryselectorall セレクタ.*(?:全|すべて)
getelementbyid id.*要素
addeventlistener イベント.*(?:登録|監視|リスナ)
stoppropagation 伝播|バブリング
preventdefault 既定.*動作|デフォルト.*動作
intersectionobserver 交差|表示領域.*入
mutationobserver dom.*変更
resizeobserver サイズ.*変更
clipboard クリップボード
geolocation 位置情報|現在地
requestanimationframe 再描画|次のフレーム
structuredclone ディープコピー|深いコピー
pushstate 履歴.*追加
stringify json.*文字列
parse json.*(?:解析|オブジェクト)
includes 含まれ|含むか
startswith 前方一致|始まる
endswith 後方一致|終わる
split 分割|区切
trim 空白.*削除
some 少なくとも|ひとつでも
every 全要素|すべて.*条件
findindex 最初.*インデックス
find 最初.*条件|条件.*最初
reduce 畳み込|累積|合計
map 各要素.*(?:変換|処理)
set 重複.*除
keys キー.*一覧
values 値.*一覧
promise.allsettled 成否|成功.*失敗
promise.all 並行.*待|すべて.*完了
""",
    "numpy": """
argsort ソート.*(?:添字|順序|インデックス)|並べ替え.*(?:添字|インデックス)
argmax 最大.*(?:位置|添字|インデックス)
argmin 最小.*(?:位置|添字|インデックス)
clip 上下限|上限.*下限|範囲.*収
linalg.norm ノルム
linalg.det 行列式
linalg.svd 特異値
allclose 近似|誤差.*比較
isnan nan.*判定|非数
nanmean nan.*平均
nonzero ゼロ以外|非ゼロ
stack 新し.*軸.*(?:重|結合|連結)
vstack 縦.*(?:重|結合|連結)
hstack 横.*(?:重|結合|連結)
repeat 要素.*繰り返
tile 敷き詰め
eye 単位行列
zeros ゼロ.*(?:配列|初期)
full 同じ値|指定.*埋め
histogram ヒストグラム
corrcoef 相関
diff 差分
meshgrid 格子
savetxt テキスト.*保存
loadtxt テキスト.*読
""",
    "kubernetes": """
ephemeral-volumes 一時.*ボリューム
disruptions 稼働.*最低|最低.*稼働|計画停止|停止.*制限
owners-dependents 所有者|ownerreferences
containers コンテナランタイム
garbage-collection ガベージ
configmap 設定.*分離|設定.*渡|構成情報
secret 機密|秘密
taint-and-toleration 汚染|テイント
priority-preemption 優先度|プリエンプション
node-pressure-eviction ノード.*逼迫
init-containers 起動前|初期化コンテナ
daemonset 各ノード|全ノード|すべてのノード
statefulset 固定.*識別|順番.*起動|ステートフル
cron-jobs 定期|スケジュール.*実行
replicaset レプリカ数.*維持
deployment ローリング|ロールバック
ingress 外部.*http
network-policies 通信.*制限
probes 生存|準備状態

assign-pod-node nodeselector|アフィニティ|affinity|ノード.*(?:配置|指定)
volumes emptydir|hostpath|一時.*ボリューム
persistent-volumes persistentvolume|永続ボリューム
resource-quotas クォータ|クオータ|名前空間.*上限
limit-range デフォルト.*制限
dns-pod-service dns|名前解決
pod-lifecycle フェーズ|ライフサイクル|再起動ポリシー
probes readiness|liveness|startupProbe|ヘルスチェック
horizontal-pod-autoscale hpa|負荷.*自動
manage-resources-containers requests|limits|メモリ.*要求
rbac rolebinding|clusterrole|ロール
service-accounts サービスアカウント
disruptions 中断|pdb
topology-spread-constraints トポロジ
pod-security-standards セキュリティ標準
""",
    "fastapi": """
response-cookies (応答|レスポンス).*(cookie|クッキー)|cookie.*設定
response-headers (応答|レスポンス).*ヘッダ
response-directly レスポンス.*直接
custom-response html.*返|ファイル.*返|カスタムレスポンス
schema-extra-example サンプル|入力例|出力例|リクエスト.*例
path-params-numeric-validations 数値.*(?:上限|範囲|制限)|上限.*下限
first-steps oauth2passwordbearer
get-current-user 現在のユーザ
oauth2-jwt jwt|パスワード.*ハッシュ
testing-dependencies 差し替え|オーバーライド|テスト.*依存
dependencies-with-yield yield|後処理
global-dependencies 全体.*依存|グローバル.*依存
classes-as-dependencies クラス.*依存
sub-dependencies 依存.*依存
request-forms-and-files フォーム.*ファイル|ファイル.*フォーム
sql-databases データベース
extra-data-types uuid|datetime
metadata タイトル|バージョン
behind-a-proxy プロキシ
websockets 双方向
templates テンプレート
router ルータ

body-nested-models 入れ子|ネスト
path-operation-configuration タグ|エンドポイント.*説明
response-model 戻り値|レスポンスモデル|出力.*制限
response-status-code 成功.*コード
handling-errors httpexception|例外|エラーハンドラ
body-fields フィールド
body-multiple-params 複数.*(?:ボディ|モデル)
body-updates 部分更新|patch
body-configuration サンプル
encoder json.*変換
cors オリジン|異なるドメイン
static-files 静的
events lifespan|起動.*終了
middleware 処理時間
metadata メタデータ
query-params-str-validations 文字数|長さ.*制限
cookie-params クッキー|cookie
header-params ヘッダ
background-tasks 応答.*後
""",
    "nginx": """
stub_status ステータス|稼働|アクティブ
split_clients 割合|a/b|パーセント
mirror ミラー|リクエスト.*(?:複製|コピー)
index 既定.*ファイル|デフォルト.*ファイル|インデックスファイル
geoip 国別|国コード
geo アドレス.*変数|ip.*地域
referer 直リンク|リファラ
secure_link 有効期限.*url|署名.*url
userid 識別.*cookie
sub 文字列.*置換|本文.*置換
gzip_static 圧縮済|事前.*圧縮
gunzip 解凍|伸長
auth_request サブリクエスト.*認証|外部.*認証
charset 文字コード
slice 分割.*キャッシュ
image_filter 画像
random_index ランダム
v2 http/2
v3 http/3|quic
upstream ラウンドロビン|重み付け|バックエンド.*複数|ヘルスチェック
log ログ.*形式|ログ.*書式
core try_files|alias|ルートディレクトリ|タイムアウト|静的|リクエスト.*サイズ
proxy websocket|プロキシ|バッファ

realip 実ip|元の.*ip|接続元|real_ip
core client_|ボディ.*サイズ|location|sendfile|keepalive|ドキュメントルート
ssl 証明書|秘密鍵|tls
headers add_header|expires|レスポンスヘッダ
auth_basic ベーシック|基本認証
proxy proxy_|キャッシュ|転送先
fastcgi php|fastcgi
map 値.*変数|マッピング
stub_status 稼働|接続状態
rewrite 書き換|リダイレクト
autoindex 一覧
access 拒否|許可
""",
    "linux": """
sleep-states サスペンド|ハイバネーション|スリープ
fs epoll|file-max|inotify
numa_memory_policy numa.*(?:割り当て|ポリシー)
ip-sysctl ip_forward|tcp_|ipv[46]
vm dirty_|overcommit|swappiness|drop_caches|仮想メモリ
kernel panic|hostname|printk|sysctl.*kernel
sysrq sysrq
kernel-parameters 起動.*(?:引数|指定)|ブートパラメータ
cgroup-v2 cgroup.*(?:統合|階層)
sched-design-cfs 公平|cfs
bonding チーミング|リンク集約
networking_scaling rss|rps
namespaces 名前空間
tracepoints トレースポイント
kprobetrace kprobe
debugfs デバッグ.*ファイル
zswap 圧縮.*スワップ
transhuge 透過.*巨大
slab スラブ

ip-sysctl ip_forward|tcp_|ipv4|ipv6
cgroup-v2 cgroup.*2
submitting-patches 提出|送付
sysrq 緊急|マジック
psi プレッシャー|pressure
dynamic-debug 動的デバッグ
hugetlbpage hugetlb|巨大ページ
oom メモリ不足
proc procfs
""",
    "python": r"""
configparser 設定ファイル|\bini\b
contextlib contextmanager|with文
difflib 差分|類似度
pathlib path\(|パス.*操作
glob ワイルドカード
fnmatch ファイル名.*パターン
itertools groupby|chain|islice|product
collections 名前付きタプル|両端
statistics 中央値|分散|標準偏差
string テンプレート
textwrap 折り返し|インデント
hashlib sha256|ダイジェスト
base64 base64
inspect シグネチャ|関数.*引数.*調べ
dataclasses dataclass
copy 深いコピー|浅いコピー
weakref 弱参照
sys sys\.|コマンドライン引数.*一覧
random 無作為|シャッフル
queue 優先度付き
timeit 実行時間|ベンチマーク
csv 区切り文字
warnings 警告
tempfile 一時.*ディレクトリ
socketserver ソケットサーバ
ipaddress ipアドレス
signal シグナル
multiprocessing プロセス.*並列|プロセスプール

collections counter|deque|defaultdict|namedtuple
functools lru_cache|partial|wraps|cached_property
contextlib コンテキストマネージャ
itertools 順列|組み合わせ|無限.*反復
decimal 十進|10進
fractions 分数
shutil ディレクトリ.*コピー|再帰.*削除
os getenv|environ|環境変数
zoneinfo タイムゾーン
datetime strftime|strptime|年月日
secrets 安全.*乱数
uuid 一意.*識別
urllib.parse url.*(?:分解|解析|エンコード)
concurrent.futures threadpoolexecutor|processpoolexecutor
unittest.mock テスト.*置き換|モック
sqlite3 sqlite
re 正規表現
zipfile zip
""",
}


def concepts(key: str, query: str) -> list[str]:
    if key in {"mdn", "javascript", "ブラウザ", "css", "numpy"}:
        specific = api_terms(key, query)
        if specific:
            return specific
    if key in {"javascript", "ブラウザ"}:
        key = "mdn"
    if key == "k8s":
        key = "kubernetes"
    return [
        term
        for line in _RULES.get(key, "").splitlines()
        if line
        for term, pattern in [line.split(" ", 1)]
        if re.search(pattern, query, re.I | re.ASCII)
    ][:3]
