"""Small Japanese clause and polarity parser for document retrieval hints."""

import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache

_CLAUSE = re.compile(r"[、。,;!?\n]+|(?:では|じゃ)なく(?:て)?|の代わりに")
_OBJECT = re.compile(r"ボリューム|ネットワーク|コンテキスト|コンテナ|イメージ|サービス|ノード|プロジェクト")
_ACTION = re.compile(
    r"(?P<lookup>一覧|列挙|表示|確認|調べ|見る|見たい|取得|探す|探したい|見つけ|見付け|洗い出|絞り込|監視|調査|検索|知りたい|リスト|閲覧|参照|把握|見せ|読み取|"
    r"\b(?:show|list|ls|inspect|ps|top)\b)"
    r"|(?P<change>削除|消去|掃除|消す|消した|取り除|片付|破棄|整理|初期化|クリア|元に戻|アンインストール|取り下げ|撤回|"
    r"再起動|停止|止め|切断|離脱|脱退|リセット|取り消|ネットワークを外|強制終了|変更した|変更する|変更(?=して)|書き換え|"
    r"\b(?:prune|rm|rmi|clean|reset|down|yank|uninstall|remove|kill|stop|disconnect|restart|leave|filter-branch)\b)",
    re.ASCII,
)
# A completed action describing the noun is not a request to perform it.
_MODIFIER = re.compile(
    r"(?:(?:され|し)て(?:いる|いない|いなかった)|された|済み?|中の?|予定|候補|対象|前|履歴|結果|時刻|日時|後の|する前|の前|した後|した(?:コンテナ|ファイル|イメージ))"
)
_NEGATIVE = re.compile(
    r"(?:を|は|に)?(?:実行|使用|させ|するの|すること)?(?:せず|せぬ|しな|したくな|することなく|ではなく|ずに|ない|なく|禁止|不要|ず)"
)
_CONTRAST = re.compile(r"(?:では|じゃ)なく|の代わりに")


@dataclass(frozen=True)
class Intent:
    lookup: bool
    change: bool
    focus: str
    target: str


@lru_cache(maxsize=512)
def parse(query: str) -> Intent:
    """Bind lookup to its nearest object; retain affirmative changes across clauses."""
    text = unicodedata.normalize("NFKC", query).lower()
    lookup = change = False
    focus = target = previous = ""
    start = 0
    for separator in [*_CLAUSE.finditer(text), None]:
        clause = text[start : separator.start() if separator else None]
        start = separator.end() if separator else len(text)
        if separator and _CONTRAST.match(separator.group()):
            continue
        objects = _OBJECT.findall(clause)
        for match in _ACTION.finditer(clause):
            tail = clause[match.end() :]
            if _NEGATIVE.match(tail):
                continue
            if match.lastgroup == "lookup":
                lookup = True
                target = objects[-1] if objects else previous
                focus = clause if objects else target + clause
            elif not _MODIFIER.match(tail):
                if match.group() in {"変更した", "消した"} and not tail.startswith("い"):
                    continue
                change = True
        if objects:
            previous = objects[-1]
    return Intent(lookup, change, focus, target)


def positive_text(text: str, actions: re.Pattern[str]) -> str:
    """Remove only a negated operation, keeping the other operations in scope."""
    return actions.sub(lambda m: "" if _NEGATIVE.match(text, m.end()) else m.group(), text)
