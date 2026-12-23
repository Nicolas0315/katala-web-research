"""Optional, archive-backed Japanese intent search over a local Unix socket."""

import json
import math
import re
import socket
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit

from . import operations
from .archive import Archive
from .japanese import PRODUCTS, identifiers
from .models import SearchResult

SUPPORTED = {"numpy", "rust", "linux", "docker", "javascript", "mdn", "css", "ブラウザ"}
AUTO_PREFIXES = tuple(sorted({"https://" + PRODUCTS[k] for k in SUPPORTED}))
LOCAL_BONUS = 0.3
MAX_RESPONSE = 256 * 1024


# Also accept goals written as dictionary forms and compact Japanese action nouns.
# Topic confidence is evaluated separately by the local worker.
_GOAL_END = re.compile(
    r"(?:する|を[^。！？?!]{1,36}(?<!で|ま)[うくぐすつぶむる]"
    r"|を(?:[^。！？?!]{1,28}(?:に|へ|で|から|して|めて|だけ|ずに|ごとに))?(?:[一-龥々]{2,5}|[ァ-ヶー]{3,})"
    r"|[をのにで][^。！？?!]{0,28}(?:確認|設定|表示|取得|追加|作成|更新|保存|削除|変更|計算|変換|出力"
    r"|検出|検証|判定|監視|実行|検索|一覧|比較|移動|分割|集計|抽出|読み込み|書き込み|並べ替え"
    r"|生成|登録|管理|参照|接続|解除|開始|終了|追跡|把握|利用|列挙|通知|区別|計測|制限|解放|破棄"
    r"|アクセス|テスト|ダウンロード|アップロード|[一-龥]{2,4}化))"
    r"[。？！?! ]*\Z"
)


_TECH = re.compile(
    "アニメーション|キーフレーム|文書ツリー|文書のツリー|コマンドライン|シリアルバス|通信路|モジュール|型引数|コンパイル単位|電子楽器|基本ソフト|入出力|割り込み|ネットワーク機器|フォーム部品|推論モデル|コンパイラ|係数|級数|外部ツール|隔離環境|配列|行列|関数|変数|メソッド|スレッド|カーネル|ドライバ|ソケット|コンテナ|イメージ|"
    "ネットワーク|ビルド|ブラウザ|イベント|要素|ストリーム|メモリ|ファイル|ポインタ|反復子|"
    "型の|型に|ベクトル|多項式|プロセス|デバイス|ボリューム|オブジェクト|符号化|ビット|"
    "パケット|プログラム|サーバー|文字列|スタイル|ページ内|アプリ|端末|センサー|割り込み"
)
_DAILY = re.compile(
    "自転車|洗濯|洗剤|蛇口|台所|冷蔵庫|家賃|教室|拾った|落とし物|切符|引っ越し|誕生日|"
    "図書館|園芸|野菜|座面|かばん|染み|食材|献立|料理|衣類|古着|服を|電車|乗車|旅行|返却|家事|"
    "掃除|宅配|郵便|運賃|故障した家具|靴|浴室|駐車場|予約を変更|布団|衣服|炊飯|水漏れ"
)


def out_of_scope(query: str) -> bool:
    """Abstain on everyday tasks only when there is no positive technical cue."""
    outside = re.search(
        "作業ツリー|ブランチ.*コミット|外部キー|表計算|スプレッドシート|トランザクション.*保存|仮想環境.*(?:導入|配布)|画面部品|子コンポーネント|リバースプロキシ|ポッド.*デプロイメント|依存パッケージ.*ロックファイル",
        query,
    )
    return bool(
        (_DAILY.search(query) and not _TECH.search(query))
        or (outside and not re.search("コンテナ|ブラウザ|カーネル|トレイト|行列|[a-zA-Z]", query))
    )


def unnamed(query: str) -> bool:
    """Restrict implicit routing to Japanese operation requests without identifiers."""
    return (
        7 <= len(query) <= 500
        and bool(re.search("[ぁ-ん]", query))
        and bool(
            re.search(
                "たい|ほしい|欲しい|方法|手順|やり方|できる|ますか|でしょうか|には|教えて|するとき|する時|られる|可能"
                "|調べる|取得する|ください|どうすれば|良いですか|よいですか",
                query,
            )
            or _GOAL_END.search(query)
            or (
                _TECH.search(query)
                and re.search(
                    r"[のをにで][^。！？]{0,32}(?:消去|移譲|交換|挿入|代入|反転|除去|結合|統合|復元|算出|削減|圧縮|展開|収集|指定|転送"
                    r"|有効化|無効化|割当|確保|拡張|縮小|初期化|取得|切替|選択|再生"
                    r"|複製|整列|合成|分類"
                    r"|送信|受信|制御|読み出し|取り出し|再起動"
                    r"|停止|診断|修正|調整|適用|実装|特定|作製|再開|中断|解析|破棄|参照"
                    r"|点灯|試験|構築|記録|処理|照合|登録解除|変更|再配置"
                    r"|宣言|選定|導入|抑制|起動|割り当て|検出|切り替え|解決|利用|指定|計測|記述|作成|確認|加算|減算|乗算|除算|転置|算定|削除|解除|調査|復号|導出"
                    r"|評価|展開|表示|格納|分解|初期設定|同期|反復|走査|変形|再利用|監査|抽出|指定|適用|読み取り|書き出し|対応|置換|総数|代替|回避|検査|切断|待機"
                    r"|並列化|実行|差し替え|取り消し|保存|取得|計算|検知)[。！？ ]*\Z",
                    query,
                )
            )
        )
        and not identifiers(query)
        and not re.search(r"[A-Za-zａ-ｚＡ-Ｚ/\\\x00-\x1f]", query)
    )


class Abstained(Exception):
    """No supported documentation family had sufficient evidence."""


def eligible(key: str, query: str) -> bool:
    if key not in SUPPORTED or not re.search("[ぁ-ん]", query):
        return False
    # The existing engine handles identifiers, CLI selectors and mixed-product questions.
    return all(token.lower() in {key, "js" if key == "mdn" else key} for token in identifiers(query))


def exchange(endpoint: str, key: str, query: str, *, audit: bool = False) -> dict:
    payload = {
        "host": "auto" if not key else urlsplit("https://" + PRODUCTS[key]).hostname,
        "query": query,
        "audit": audit,
    }
    with socket.socket(socket.AF_UNIX) as connection:
        connection.settimeout(2.0)
        connection.connect(endpoint)
        connection.sendall(json.dumps(payload, ensure_ascii=False).encode() + b"\n")
        with connection.makefile("rb") as stream:
            raw = stream.readline(MAX_RESPONSE)
    if not raw.endswith(b"\n"):
        raise ValueError("Truncated intent response")
    data = json.loads(raw)
    if not key and data == {"hits": [], "abstained": True}:
        raise Abstained
    if not isinstance(data, dict) or not isinstance(data.get("hits"), list) or not 1 <= len(data["hits"]) <= 16:
        raise ValueError("Invalid intent response")
    return data


def competitive(data: dict) -> bool:
    """Only a neighbouring gap at most as large as the maximum bonus can change the sort."""
    hits = data["hits"]
    if any(not isinstance(hit, dict) for hit in hits):
        raise ValueError("Invalid intent hit")
    return any(float(a["score"]) - float(b["score"]) <= LOCAL_BONUS for a, b in zip(hits, hits[1:]))


def resolve(
    archive: Path,
    key: str,
    query: str,
    data: dict,
    local: list[SearchResult] | None = None,
    *,
    source: str = "intent35",
    passages: list[SearchResult] | None = None,
    route: str | None = None,
    guides: list[SearchResult] | None = None,
) -> list[SearchResult]:
    if data.get("mode", "intent35") != source or (not key and source != "intent36"):
        raise ValueError("Unexpected intent worker version")
    prefix = ("https://" + PRODUCTS[key],) if key else AUTO_PREFIXES
    hits: list[SearchResult] = []
    corroborated = {hit.url: i for i, hit in enumerate((local or [])[:5], 1)}
    seen = set()
    from .page_aliases import PREFIX, identity

    families = set()
    with closing(Archive(archive, read_only=True)) as db:
        urls = [x.get("url") for x in data["hits"] if isinstance(x, dict)]
        if len(urls) > 64 or not all(isinstance(u, str) for u in urls):
            raise ValueError("Invalid intent URLs")
        pages = {}
        # The worker returns at most 16 hits. Pad the last block with SQL NULLs.
        for start in range(0, len(urls), 16):
            block = urls[start : start + 16]
            args = [
                PREFIX + "ma.%",
                PREFIX + "lib.scimath.%",
                PREFIX + "emath.%",
                *block,
                *([None] * (16 - len(block))),
            ]
            for u, title, snippet, body in db.conn.execute(
                "SELECT url,title,substr(content,1,480),CASE WHEN url LIKE ? OR url LIKE ? OR url LIKE ? THEN content END "
                "FROM pages WHERE url IN (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                args,
            ):
                pages[u] = (title, snippet, body)
        for item in data["hits"]:
            if not isinstance(item, dict):
                raise ValueError("Invalid intent hit")
            url = item["url"]
            score = float(item["score"])
            logit = item.get("logit")
            if (
                not isinstance(url, str)
                or not url.startswith(prefix)
                or url in seen
                or not math.isfinite(score)
                or (logit is not None and not math.isfinite(float(logit)))
            ):
                raise ValueError("Invalid intent page")
            seen.add(url)
            row = pages.get(url)
            if row is None:
                raise ValueError("Index and archive differ")
            if source == "intent36":
                group = identity(url, row[2])
                if group in families:
                    continue
                families.add(group)
            rank = len(hits) + 1
            ranks = {source: rank}
            if url in corroborated:
                ranks["rustxng"] = corroborated[url]
            hits.append(
                SearchResult(
                    url=url,
                    title=row[0],
                    snippet=row[1],
                    source=source,
                    rank=rank,
                    score=score + (LOCAL_BONUS / ranks["rustxng"] if "rustxng" in ranks else 0.0),
                    metadata={
                        "engine_ranks": ranks,
                        "intent_score": score,
                        "gpu_logit": logit,
                    },
                )
            )
    hits.sort(key=lambda h: -h.score)
    if source == "intent36":
        from . import goal_comparison

        goal_comparison.compare(query, hits, goal_comparison.model(archive))
        from . import bilingual_sections

        if route == "system" or (route is None and bilingual_sections.system_operation(query)):
            hits.sort(key=lambda h: not h.url.startswith("https://docs.kernel.org/"))
        elif passages:
            if guides:
                guide_urls = {g.url for g in guides}
                hits = guides + [h for h in hits if h.url not in guide_urls]
            hits = bilingual_sections.combine(query, hits, passages)
    for i, h in enumerate(hits, 1):
        h.rank = i
        h.score = 1.0 / i
    # The read-only blocklist still applies to explicit GUI requests.
    gui = key == "docker" and re.search("画面から|画面上|管理画面|画面で|コマンド.*使わず", query)
    operations.apply(query, hits, prefer_cli=not gui)
    if source == "intent36" and not key:
        from . import page_context

        page_context.refine(query, hits)
    if not hits:
        raise ValueError("No applicable intent results")
    return hits[:5]


def unsupported_terms(query: str, hits: list[SearchResult]) -> bool:
    """Avoid presenting unrelated fallback pages for a Japanese request naming a tool."""
    if not re.search("[ぁ-ん]", query) or not hits:
        return False
    names = set(re.findall(r"(?<![a-zA-Z0-9])[a-zA-Z][a-zA-Z0-9]{3,}", query.lower()))
    names -= {"http", "https", "html", "json", "data", "false", "true", "null", "error", "file"}
    if not names:
        return False
    preview = " ".join(f"{h.url} {h.title} {h.snippet}" for h in hits[:5]).lower()
    return not any(name in preview for name in names)
