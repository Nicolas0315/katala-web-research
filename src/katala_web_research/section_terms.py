"""Product-local section postings for bilingual operation queries."""

import math
import re
import sqlite3
from collections import defaultdict
from contextlib import closing
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

from .archive import Archive
from .models import SearchResult
from .shortlist import expand

WORDS = re.compile("[a-z][a-z0-9]{1,}|[ァ-ヶー一-龥]{2,}")
EXTRA = """音声 audio sound
再生 play playback
送信 send push
接続 connect connection
切断 disconnect
実行 run execute
デバイス device
起動 start boot
作成 create
表示 show display
一覧 list
検出 detect
制御 control
設定 configuration config
無効 disable
有効 enable
転送 transfer
統計 statistics
計算 calculate compute
削除 delete remove
入出力 io
記録 log record
待ち queue wait
装置 device
書き込 write
領域 region
変換 convert transform
共有 shared share
反転 reverse flip
生成 generate create
復元 restore
範囲 range
書式 format
中止 abort cancel
圧縮 compress
音量 volume
許可 permission allow
変更 change update
割り当 allocate allocation
置換 replace
ファイル file
受信 receive
読み込 read load
結果 result output
後ろ last end
末尾 last end
組み合 combin
並べ sort order
逆順 reverse
検索 search find
行列 matrix
文字列 string
画像 image
動画 video media
時刻 time
履歴 history
取得 get return
通知 notify event
配信 stream
構成 config configuration
大きさ size
比較 compare
順番 order
複製 copy clone
挿入 insert
分割 split
繰り返 repeat
保存 store save
複数 multiple
処理 process handling
並列 parallel
同期 sync
形式 format
数値 number numeric
抽出 extract
絶対 absolute
連続 continuous
空白 space whitespace
小数 decimal
画面 screen
表示 display
時間 time
位置 position
確認 check
個数 count
幅 width
高さ height
移動 move
文字 character
読み取 read
最小 minimum min
最大 maximum max
要求 request
応答 response
データ data
結合 join concatenate
ドライバ driver
拡張 extension
範囲 range
名前 name
一時 temporary
メモリ memory
遅延 delay
最初 first
配列 array
実数 real
複素 complex
要素 element
境界 boundary
端末 terminal
下線 underline
非同期 async
選択 select
割当 allocation
終了 exit end
停止 stop
プラグイン plugin
初期化 initialize init
コンテナ container
ビルド build
メッセージ message
容量 capacity
削る trim"""
TERMS = [r.split() for r in EXTRA.splitlines()]


def tokens(text: str) -> set[str]:
    found = set()
    for w in WORDS.findall(text.lower()):
        if w.isascii():
            found.add(w)
            if len(w) > 3 and w.endswith("s"):
                found.add(w[:-1])
        else:
            for n in (2, 3):
                found.update(w[i : i + n] for i in range(len(w) - n + 1))
    return found


def generation(path: Path) -> tuple[int, int, int]:
    state = path.stat()
    return state.st_dev, state.st_ino, state.st_ctime_ns


def catalog(path: Path) -> list[tuple[str, str]]:
    return _catalog(path, generation(path))


@lru_cache(maxsize=2)
def _catalog(path: Path, version: tuple[int, int, int]) -> list[tuple[str, str]]:
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as conn:
        return conn.execute("SELECT url,title FROM docs ORDER BY id").fetchall()


def retrieve(db: Archive, directory: Path, query: str, prefix: str) -> list[SearchResult]:
    path = (directory / "chunks.sqlite").resolve()
    version = generation(path)
    docs = _catalog(path, version)
    words = tokens(query) | expand(query)
    for key, *vals in TERMS:
        if key in query:
            words.update(vals)
    scores: dict[int, float] = defaultdict(float)
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as conn:
        # The connection pins the file. Reject a swap between the two opens.
        if generation(path) != version:
            raise sqlite3.OperationalError("Section index replaced during lookup")
        for word in sorted(words)[:80]:
            row = conn.execute(
                "SELECT n,ids FROM postings WHERE host=? AND term=?", (urlsplit(prefix).netloc, word)
            ).fetchone()
            if not row:
                continue
            n, blob = row
            weight = math.log1p(180 / n) * (1.35 if len(word) > 2 else 1)
            for v in memoryview(blob).cast("I"):
                scores[v >> 2] += weight * (1 + (v & 3) * 0.65)
    best: dict[int, tuple[float, int]] = {}
    for section, value in scores.items():
        i = section >> 12
        if docs[i][0].startswith(prefix) and (i not in best or best[i][0] < value):
            best[i] = (value, section & 4095)
    hits: list[SearchResult] = []
    for i in sorted(best, key=lambda k: (-best[k][0], k))[:60]:
        u, t = docs[i]
        score, part = best[i]
        r = db.conn.execute(
            "SELECT substr(content,?,420) FROM pages WHERE url=?", (max(1, (part - 1) * 640 + 1), u)
        ).fetchone()
        if r:
            hits.append(
                SearchResult(
                    url=u,
                    title=t,
                    snippet=r[0],
                    source="chunks",
                    rank=len(hits) + 1,
                    metadata={"chunk_score": score, "chunk": part},
                )
            )
    return hits
