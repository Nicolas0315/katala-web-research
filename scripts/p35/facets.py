"""Soft, directional evidence for operation conditions and the receiver of an API."""

import re
from urllib.parse import urlsplit

# Match a command's final action separately from its subject. A bare "list" is
# weak evidence. Explicitly requesting a terminal remains a separate preference.
COMMAND = r"^/reference/cli/(?:[^/]+/)+"
ACTIONS = (
    (r"一覧|列挙|リストアップ", "ls|list|ps", "inspect"),
    (r"詳細(?:情報)?を|詳しく調べ|個別情報", "inspect", "ls|list|ps"),
    (r"新規作成|新しく作|を作成|を作りたい", "create", "rm|remove|prune"),
    (r"有効に|有効化", "enable", "disable"),
    (r"無効に|無効化", "disable", "enable"),
    (r"書き出|エクスポート", "export", "import"),
    (r"取り込|インポート", "import", "export"),
    (r"アップロード|プッシュ|レジストリに送", "push", "pull"),
    (r"ダウンロード|レジストリから取得|手元に引き", "pull", "push"),
    (r"再起動", "restart", "stop|start"),
    (r"(?<!再)起動|開始", "start", "stop"),
    (r"停止", "stop", "start"),
)
SUBJECTS = (
    ("ボリューム|永続化領域", "volume"),
    ("ネットワーク", "network"),
    ("イメージ", "image"),
    ("言語モデル|推論モデル", "model"),
    ("プラグイン|拡張機能", "plugin"),
    ("サンドボックス|隔離環境", "sbx"),
    ("デスクトップ", "desktop"),
    ("ツールサーバー|ツールサーバ", "mcp"),
)


def command_conditions(query):
    if re.search("(?:コマンド|端末)(?:を|は)?(?:使わ|使いたくな|使用せず)", query):
        return
    # Listing unused objects is different from discarding them. If more than one
    # action is explicit, defer to semantic ranking.
    cleanup = bool(re.search("未使用|使われていない|使用していない|使っていない|不要なものをまとめて", query))
    removal = (
        ("削除|取り除|消去|消したい|整理|一掃", "prune", "rm|remove")
        if cleanup
        else ("削除|取り除|消去|消したい", "rm|remove", "create|add|prune")
    )
    matches = [
        (yes, no)
        for pattern, yes, no in (*ACTIONS, removal)
        if re.search(r"(?:" + pattern + r")(?!を?(?:せず|しな|したくな|せぬ|されな|できな|中))", query)
    ]
    if len(matches) == 1:
        yes, no = matches[0]
        yield COMMAND + "(?:" + yes + ")$", COMMAND + "(?:" + no + ")$", 0.85
    subjects = [name for pattern, name in SUBJECTS if re.search(pattern, query)]
    if len(subjects) == 1 and (matches or re.search("端末|コマンド", query)):
        yield r"^/reference/cli/(?:docker/)?" + subjects[0] + r"(?:/|$)", "", 0.6


def conditions(query, host):
    """Yield compatible and conflicting document features. Absence of evidence is neutral."""

    def asks(pattern):
        return re.search(pattern, query)

    if host == "numpy.org":
        if asks("メモリマップ|ファイル.*(?:割り当|割り付|メモリに対応|マップ)|ファイル上の配列"):
            yield r"\.memmap\.", r"\.(?:ndarray|matrix|recarray|chararray)\.", 1.5
        elif asks("文字列(?:の)?専用|従来の文字列|旧式の文字|文字配列のクラス"):
            yield r"\.chararray\.", r"\.(?:ndarray|matrix|recarray|memmap)\.", 1.4
        elif asks("レコード(?:スカラー|一件|単体)|(?:一件|一つ|一個)のレコード"):
            yield r"\.record\.", r"\.recarray\.", 1.05
        elif asks("レコード配列|構造化(?:された)?配列") and not asks("データ型|マスク"):
            yield r"\.recarray\.", r"\.(?:ndarray|record|matrix)\.", 0.7
        if asks("コピー|複製|共有したい|実体を共有|同じメモリ"):
            if asks(
                "(?:コピー|複製)(?:を)?(?:せず|しない|しな(?:く|い)|なし|避け|不要|省)|同じメモリ|共有したい|実体を共有"
            ):
                yield r"\.(?:view|as(?:any)?array|frombuffer)$", r"\.(?:__deepcopy__|__copy__|copy|array)$", 1.15
            elif asks("(?:コピー|複製)(?:を)?(?:作|し|する|取得)|独立した|別の領域"):
                yield r"\.(?:copy|array)$", r"\.(?:view|as(?:any)?array)$", 0.85
        if asks("何次元|次元数|次元の数|軸の(?:本数|数)|軸が何本"):
            yield r"\.ndim$", r"\.(?:shape|size|nbytes)$", 1.15
        elif asks("全要素数|全要素の数|要素数の合計|全部で何個"):
            yield r"\.size$", r"\.(?:ndim|shape|nbytes)$", 1.0
        if asks("同じ形|同じ大きさ|形状を引き継|配列になら|同じ型と|形を保"):
            yield r"_like$", r"\.(?:full|ones|zeros|empty)$", 1.0
        elif asks("(?:形|サイズ|次元|形状)(?:と型)?を指定"):
            yield r"\.(?:full|ones|zeros|empty)$", r"_like$", 0.7
        if asks("上限|下限|上下|範囲外|境界"):
            if asks("収め|丸め|置き換|置換|制限|切り詰"):
                yield r"\.clip$", r"\.masked_(?:outside|inside|greater|less)", 1.1
            elif asks("無効に|マスクする|マスクしたい|隠したい"):
                yield r"\.masked_(?:outside|inside|greater|less)", r"\.clip$", 0.85
        if asks("バイト|容量|メモリ使用量"):
            if asks("(?:各|一|ひとつの|ひと)?要素(?:あたり|分|一つ|ひとつ)|各要素|一要素|要素のバイト"):
                yield r"\.itemsize$", r"\.nbytes$", 1.15
            elif asks("合計|総|全体|すべて|全要素"):
                yield r"\.nbytes$", r"\.itemsize$", 1.15
        if asks("エルミート|エルミット"):
            if asks("物理"):
                yield r"\.hermite\.", r"\.hermite_e\.", 1.45
            elif asks("確率"):
                yield r"\.hermite_e\.", r"\.hermite\.", 1.45
        if asks("べき級数|冪級数|通常の多項式|単項式基底"):
            yield r"\.polynomial\.polynomial\.", r"\.polynomial\.(?:cheby|hermite|laguerre|legendre)", 1.2
        if asks("定義域|入力区間|値域|出力区間"):
            if asks("写(?:し|され|す|った).*先|写像先|変換後|移した先|対応先"):
                yield r"\.window$", r"\.domain$", 1.0
            elif asks("写像元|変換前|元の区間"):
                yield r"\.domain$", r"\.window$", 1.0
            elif asks("定義域|入力区間") and not asks("写像|変換|値域|出力区間"):
                yield r"\.domain$", r"\.window$", 0.9
            elif asks("値域|出力区間") and not asks("写像|変換|入力区間|定義域"):
                yield r"\.window$", r"\.domain$", 0.9
        side = asks(r"(左|右)(?:側|端)?(?:に|へ)?(?:寄せ|詰め|揃え|そろえ|ぞろえ)")
        padding = asks(r"(左|右)(?:側|端)?(?:に|を|へ).{0,8}(?:埋|補|足|追加|挿入)")
        if side or padding:
            left = (side[1] == "左") if side else (padding[1] == "右")
            yield (r"\.ljust$", r"\.rjust$", 1.4) if left else (r"\.rjust$", r"\.ljust$", 1.4)
        edge = asks(r"(左|右)(?:端|側|から)|(?:^|の)(先頭|末尾)")
        if edge and asks("除|削|落と|取り去"):
            if edge[1] == "左" or edge[2] == "先頭":
                yield r"\.lstrip$", r"\.r?strip$", 1.3
            else:
                yield r"\.rstrip$", r"\.l?strip$", 1.3
        if asks("文字列|文字の配列") and not asks("旧|従来|互換|メソッド|専用の配列"):
            yield r"\.strings\.", r"\.char\.", 0.45
        if asks("係数|級数|次数|高次の項|多項式"):
            if asks("個数|項数|(?:係数|項)の数|長さ|何個|何項"):
                yield r"\.truncate$", r"\.cutdeg$", 1.25
            elif asks("(?:次数|何次).{0,7}(?:指定|決め|上限|まで)|最高次数|最大の?次数"):
                yield r"\.cutdeg$", r"\.truncate$", 1.25
            if asks("入力と同じ|そのまま返|恒等"):
                yield r"\.identity$", r"(?:zero|one)$", 1.35
            if asks("次数ごと|次数別|各次数|一列ずつ|基底|各項") and asks("列に|行列|列として"):
                yield "vander", r"\.basis$", 1.15
            if asks("三変数|三次元|空間内の点|三軸"):
                yield r"(?:grid|val|vander)3d$", r"(?:grid|val|vander)(?:2d)?$", 1.0
            elif asks("二変数|二次元|平面|二軸|縦横"):
                yield r"(?:grid|val|vander)2d$", r"(?:grid|val|vander)(?:3d)?$", 1.0
        if asks("文字列") and asks("かを|か判定|か調べ|か確認|判別") and not asks("変換|置き換|置換"):
            checks = [
                ("英数字|文字(?:か|または|と)数字|数字(?:と|か|または)文字", "alnum"),
                ("空白だけ|空白のみ|空白文字だけ", "space"),
                ("英字|アルファベット", "alpha"),
                ("数字だけ|すべて数字|数字のみ", "digit"),
                ("小文字だけ|すべて小文字", "lower"),
                ("大文字だけ|すべて大文字", "upper"),
            ]
            for hint, word in checks:
                if asks(hint):
                    yield rf"\.is{word}$", r"\.is(?:alnum|alpha|digit|space|lower|upper)$", 1.1
                    break
        if asks("多項式|級数") and asks("区間|定義域") and not asks("同じ|一致|変換する|評価する"):
            if asks("写した先|移した先|変換後|対応先|出力区間"):
                yield r"\.window$", r"\.domain$", 0.95
            elif asks("元の定義域|入力区間|写す前の"):
                yield r"\.domain$", r"\.window$", 0.95
        if asks("データ型|部分配列"):
            if asks("形状(?:も|と|の組)|形状を含|組で|組を"):
                yield r"\.subdtype$", r"\.dtype\.base$", 1.0
            elif asks("基底|形状.*(?:除|不要|外|省|無視)|型だけ|一個分"):
                yield r"\.dtype\.base$", r"\.subdtype$", 1.25
        if asks("マスク") and asks("比較|等し|違う|異なる") and asks("引き継|維持|残|もマスク"):
            yield r"\.ma\.(?:not_)?equal$", r"masked_", 1.0
        if asks("型全体|クラス全体|型そのもの|型の概要|クラスの概要|型自体|クラス自体"):
            # A module-level function may also be a single path component.
            # Limit class-level preferences to the corresponding receiver.
            receivers = (
                ("マスク", r"ma\.masked_?array"),
                ("メモリマップ", "memmap"),
                ("構造化|レコード配列", "recarray"),
                ("多次元配列", "ndarray"),
                ("データ型", "dtype"),
                ("行列", "matrix"),
            )
            for clue, key in receivers:
                if asks(clue):
                    yield rf"/numpy\.{key}$", rf"/numpy\.{key}\.", 1.55
                    break
            else:
                yield r"/numpy\.[^.]+$", r"/numpy\.[^.]+\.", 0.65
        elif asks("属性|プロパティ|形状|倍率|係数の配列|ずらし幅|フィールド|メモリの配置"):
            yield r"(?:/numpy\.|\.numpy\.).+\.[^.]+$", r"/numpy\.[^.]+$", 0.45
            if asks("倍率|ずらし幅|オフセット|一次変換"):
                yield r"\.mapparms$", "", 1.0
        if asks("多次元配列") and not asks("マスク|レコード|行列"):
            yield r"\.ndarray(?:\.|$)", "", 0.5
    elif host == "doc.rust-lang.org":
        if asks("クロージャ|呼び出し可能な型"):
            asynchronous = asks("非同期")
            call = r"/ops/trait\." + ("async" if asynchronous else "") + "fn"
            forms = r"(?:once|mut)?$"
            if asynchronous:
                yield call + forms, r"/ops/trait\.fn" + forms, 1.25
            once = asks("一度(?:だけ|きり)|一回(?:だけ|限り)|使い切|取り込んだ値を消費")
            shared = asks("変えず|変えない|変更しな|変更せず|書き換えず|読み取り専用|共有参照")
            if once and not asks("一度だけで(?:はなく|なく)|一度しか.*ないと困"):
                yield call + "once$", call + "(?:mut)?$", 1.25
            elif shared:
                yield call + "$", call + "(?:mut|once)$", 1.1
            elif asks("可変|書き換|変更|更新|変えて|変えられ"):
                yield call + "mut$", call + "(?:once)?$", 1.15
            elif asks("何度|繰り返|複数回"):
                yield call + "(?:mut)?$", call + "once$", 0.85
        if asks("拡張(?!子)|環境固有|固有の機能|固有のメソッド|固有の操作|固有の情報"):
            yield r"/trait\.[^/]+ext$", r"/(?:struct|enum)\.", 1.05
        elif asks("環境.*共通|環境に依存せず|移植可能|環境を問わず"):
            yield r"^/std/(?!os/)", r"/os/|/trait\.[^/]+ext$", 0.8
        if asks("スライス|部分列|区間") and not asks("ポインタ|メモリ領域"):
            if asks("重なら|重複しな|重なり(?:の|が)?ない"):
                yield r"chunks(?:exact)?(?:mut)?$", r"windows$", 0.9
            elif asks("ずつずら|滑らせ|重なり|重なる|スライド"):
                yield r"windows$", r"chunks(?:exact)?(?:mut)?$", 0.95
        if asks("ファイル記述子|ハンドル|ソケット"):
            if asks("寿命|ライフタイム|借り|借用"):
                yield r"(?:as|borrowed)(?:fd|handle|socket)$", r"raw(?:fd|handle|socket)$", 0.95
            elif asks("生の|生ハンドル|生ソケット|整数として"):
                yield r"raw(?:fd|handle|socket)$", r"(?:as|borrowed)(?:fd|handle|socket)$", 0.95
        if asks("検査|検証|妥当性|確認") and asks("変換|直し|戻し|取り出し|文字列|バイト列"):
            if asks("(?:検査|検証|確認)(?:を)?(?:省|飛ば|しな|せず|なし)|未検査"):
                yield r"unchecked", "", 0.8
            elif asks("(?:検査|検証|確認)し(?:て|た)|妥当性を|不正な.*エラー"):
                yield "", "unchecked", 1.2
        if asks("大文字") and not asks("小文字|先頭だけ|単語の先頭"):
            yield r"touppercase$", r"to(?:title|lower)case$", 1.1
        elif asks("小文字") and not asks("大文字"):
            yield r"tolowercase$", r"to(?:title|upper)case$", 1.1
        borrowed = asks(
            r"借用|借り|参照のまま|(?:移|渡|手放|消費|奪|失|放棄)(?:さ|し|わ)?(?:ず|ない|なく)|所有権.*(?:保っ|残し|維持)"
        )
        owned = asks(r"消費|所有権|所有して|使い切|手放して|所有する")
        transfer = r"/(?:struct|trait|fn)\.into|::into_|(?:\(|, )self\)"
        borrow = r"/trait\.(?:as|borrow)|/struct\.(?:iter|keys|values)(?:mut)?$|::iter\b|\(&[^)]*self\)"
        if borrowed:
            yield borrow, transfer, 1.15
        elif owned:
            yield transfer, borrow, 0.95
        if asks("スライス|反復子|イテレータ|分割|配列|マップ|区切|取り出"):
            if asks("書き換|変更し|変更可能|可変参照|上書|更新し") and not asks("変更しな|書き換えず|変更せず"):
                yield r"mut$|&mut self", "", 0.95
            elif asks("読み取るだけ|読み取り専用|共有参照|不変参照|変更しな|書き換えず|変更せず"):
                yield r"\.(?:r?chunks(?:exact)?|r?splitn?|iter|keys|values)$", r"mut$", 0.95
            if asks("余り|端数|余った|余る|短い|満たない"):
                if asks("除い|省い|含めず|含めな|残し|別に|切り捨|捨て"):
                    yield r"chunks?exact(?:mut)?$", r"chunks?(?:mut)?$", 1.2
                elif asks("も含|含めて|も取り|も返"):
                    yield r"chunks?(?:mut)?$", r"chunks?exact(?:mut)?$", 1.1
            if asks("(?:末尾|後ろ|終端|最後)(?:側)?から|逆順|後ろ向き"):
                yield r"\.(?:r(?:split|chunks|matches)|rev)", r"\.(?:split|chunks|matches)", 1.0
            elif asks("(?:先頭|前|最初)(?:側)?から|前向き"):
                yield r"\.(?:split|chunks|matches)", r"\.(?:r(?:split|chunks|matches)|rev)", 0.8
        if asks("ロック|相互排他|排他制御"):
            if asks("破棄|解放|解除|スコープを抜け|ガード|保持する間"):
                yield r"guard$", r"\.(?:mutex|rwlock)$", 1.1
            elif asks("ロック自体|ロックを作|ロックで保護|複数の読み手"):
                yield r"\.(?:mutex|rwlock)$", r"guard$", 0.9
        if asks("代入") and asks("演算|演算子|計算"):
            yield "assign$", "", 0.85
        if asks("反復子|イテレータ|戻り値|返される型"):
            if asks("戻り値の?型|返される型|返す型|反復子の型|具体型|返り値の型"):
                yield r"/(?:struct|enum|type)\.", r"/fn\.", 1.15
            elif asks(r"(?:作|生成|得|返).{0,7}関数|関数を(?:使|呼|調)"):
                yield r"/fn\.", r"/(?:struct|enum)\.", 1.0
            if asks("置き換|入れ替|差し替|置換"):
                yield r"\bsplice\b", r"\b(?:split|chunks)", 1.1
        if asks("集合|マップ|連想配列|ハッシュ表"):
            if asks("木構造|平衡木|キー順|昇順|小さい順|ソートされた"):
                yield r"/btree_|::btree", r"/hash_|::hash|/(?:array|vec|slice|collections|option|result)/", 1.1
            elif asks("ハッシュ"):
                yield r"/hash_", r"/btree_", 0.7
            if asks("集合"):
                yield r"_set/", r"_map/|/binary_heap/|/array/|/linked_list/", 0.8
            elif asks("マップ|連想配列|ハッシュ表"):
                yield r"_map/", r"_set/", 0.6
        if asks("複製|コピー"):
            if asks("明示|必要なとき|自分で呼"):
                yield r"\.clone$", r"\.copy$", 1.0
            elif asks("暗黙|自動で|代入時"):
                yield r"\.copy$", r"\.clone$", 1.0
        if asks("一度だけ|一回だけ|一つだけ|一個だけ") and asks("反復子|イテレータ|値を返|要素を返"):
            yield r"\.once(?:with)?$", r"\.(?:repeat|cycle)", 1.0
        elif asks("繰り返|無限|何度も") and asks("反復子|イテレータ|値を返|要素を返"):
            yield r"\.(?:repeat|cycle)", r"\.once(?:with)?$", 0.9
        if asks("同じ値|決まった値") and not asks("クロージャ|関数で生成"):
            yield r"\.(?:once|repeat)$", r"\.(?:once|repeat)with$", 0.65
    elif host == "developer.mozilla.org":
        if asks("アニメーション") and not asks("開始|停止|完了"):
            if asks("基準値|基本値|基底値|反映されない|適用する前|適用前|元の値"):
                yield "/baseval$", "/animval$", 1.0
            elif asks("反映|適用中|動いている|補間|現在の値"):
                yield "/animval$", "/baseval$", 1.0
        if asks("スタイル|スタイルシート"):
            if asks("外部|リンク要素"):
                yield "/htmllinkelement/", "/htmlstyleelement/", 1.15
            elif asks("埋め込|スタイル要素|文書内に記述"):
                yield "/htmlstyleelement/", "/htmllinkelement/", 1.15
        if asks("範囲|選択") and asks("始点|起点|開始|終点|終了|末端"):
            if asks("何文字目|何番目|オフセット|文字数|からの位置"):
                yield "(?:start|end)offset$", "(?:start|end)container$", 0.95
            elif asks("含むノード|含んでいるノード|どのノード"):
                yield "(?:start|end)container$", "(?:start|end)offset$", 0.95
        if asks("パス") and asks("描画|塗り|輪郭|線を描|矩形|長方形"):
            if asks("描画せず|塗りつぶさず|描かず|パスに追加|パスへ|パスに加"):
                yield r"/(?:rect|arc|arcto|lineto|ellipse|moveto|.*curveto)$", r"/(?:fill|stroke)(?:rect)?$", 1.15
            elif asks("輪郭|縁取り|枠線"):
                yield r"/stroke(?:rect)?$", r"/(?:rect|fill|fillrect|lineto)$", 0.95
            elif asks("塗りつぶ|塗り潰"):
                yield r"/fill(?:rect)?$", r"/(?:rect|stroke|strokerect)$", 0.95
        if asks("文字列(?:に|へ)(?:変換|直|変え)|文字列化|文字列表現"):
            yield r"/(?:to(?:locale)?string|serialize[a-z]*)$", "", 0.98
        if asks("複数行|多行|テキストエリア|改行でき"):
            yield "/htmltextareaelement/", "/htmlinputelement/", 1.15
        elif asks("単一行|一行の|一行だけ|一行入力"):
            yield "/htmlinputelement/", "/htmltextareaelement/", 1.1
        if asks("ストリーム|逐次|少しずつ|分割して"):
            yield r"(?:encoder|decoder)stream/", r"(?:encoder|decoder)/", 1.0
        elif asks("一括|まとめて|一度に"):
            yield r"(?:encoder|decoder)/", r"(?:encoder|decoder)stream/", 0.85
        if asks("イベントから|通知から|イベントの中|通知の中|イベントで渡|渡されたイベント"):
            yield r"event/", r"_event$", 1.05
        elif asks("検知|検出|通知を受|知らせて|瞬間に|イベントを受|監視したい") and not asks(
            "監視.*(?:やめ|解除)|検出.*(?:内容|データ)"
        ):
            yield r"_event$", r"event/", 0.65
        if asks("兄弟要素|隣の要素|次の要素|前の要素"):
            yield r"elementsibling$", r"/(?:previous|next)sibling$", 1.05
        if asks("初期値|既定値|デフォルト値"):
            yield "/defaultvalue$", "/value$", 1.0
        elif asks("現在の値|現在値|設定中の値"):
            yield "/value$", "/defaultvalue$", 1.0
        if asks("トラック") and asks("音声|映像|ストリーム|配信|メディア"):
            yield "/mediastreamtrack/", "/mediastream/", 1.0
        elif asks("ストリーム全体"):
            yield "/mediastream/", "/mediastreamtrack/", 1.0
        if asks("そのものを|直接変更|その場で|上書き") and asks("変換行列|座標変換|回転|拡大縮小"):
            yield "/dommatrix/[^/]*self$", "/dommatrixreadonly/", 1.2
        if asks("一度だけ|一回だけ|単発|一度きり|一回限り"):
            yield "timeout$", "interval$", 1.3
        elif asks("繰り返|周期的|何度も|時間ごと|間隔で|定期的"):
            yield "interval$", "timeout$", 1.3
        if asks("取り消|取消|キャンセル|予約を解除|予約を止"):
            yield r"/clear(?:interval|timeout)$", r"/set(?:interval|timeout)$", 0.7
        if asks("サービスワーカー"):
            if asks("ページ(?:側|で|が|に)|クライアント側|サービスワーカーから"):
                yield "/serviceworkercontainer/", "/serviceworkerglobalscope/", 1.35
            elif asks("サービスワーカー(?:内|自身|上|で|に|が|側)|ページから"):
                yield (
                    "/serviceworkerglobalscope/",
                    "/(?:serviceworkercontainer|worker|dedicatedworkerglobalscope)/",
                    1.35,
                )
        elif asks("ワーカー(?:内|上|で|側)"):
            yield "/workerglobalscope/", "/window/", 0.95
        elif asks("ウィンドウ|ウインドウ|ウィンドー") and asks("イベント|予約|一定時間|タイマー"):
            yield "/window/", "/workerglobalscope/", 0.6
        if asks("メッセージ|通信"):
            if asks("復元でき|復号でき|逆直列化.*失敗|読み取れな|変換でき"):
                yield "/messageerror_event$", "/message_event$", 1.3
            elif asks("届い|届く|受信|受け取"):
                yield "/message_event$", "/messageerror_event$", 0.7
        if asks("文書全体|ページ全体|文書で"):
            yield "/document/[^/]+_event$", "/element/[^/]+_event$", 1.0
        elif asks("要素(?:で|が|自体|に)|特定の要素"):
            yield "/element/[^/]+_event$", "/document/[^/]+_event$", 0.85
        if asks("イベント"):
            if asks("発生元|最初に|元の要素"):
                yield "/target$", "/currenttarget$", 1.2
            elif asks("登録され|リスナーを登録|処理中の要素"):
                yield "/currenttarget$", "/target$", 1.2
        if asks("作りたい|作成したい|新しく作|生成したい|初期化したい") and not asks("作成したい.*(?:条件|確認)"):
            yield r"/([^/]+)/\1$", "", 0.95
        if asks("読み込み.*(?:時刻|時間)|ロード.*時刻"):
            yield "/loadtime$", "/rendertime$", 1.1
        elif asks("描画.*(?:時刻|時間)"):
            yield "/rendertime$", "/loadtime$", 1.1
        if asks("記述子"):
            yield "descriptor/", "characteristic/", 0.85
        if asks("保存済み|再読込せず|キャッシュされ|読み直さず"):
            yield "/value$", "/readvalue$", 0.9
    elif host == "docs.kernel.org":
        if asks("カーネル|開発者|パッチ") and asks("レビュー|変更を提案|提出前|投稿前"):
            yield "^/process/|/maintainer/", "/admin-guide/", 0.8
        elif asks("システム管理者|管理者向け|管理者として"):
            yield "^/admin-guide/", "^/process/", 0.65
        if asks("ネットワーク機器|ネットワークカード|スイッチ|ネットワークアダプタ") and asks(
            "ファームウェア|ドライバの版|版情報"
        ):
            yield "/devlink/", "", 0.8
        elif asks("ソケット") and asks("送信|受信|接続|通信"):
            yield "socket|/netlink", "/devlink/", 0.7
        if asks("設計|内部構造|実装の仕組み|アーキテクチャ"):
            yield "design|architecture|internals", "usage|howto|user-guide", 0.85
        if asks("保守担当|メンテナ|パッチ.*(?:投稿|提出|送)|修正.*投稿|取り込みを依頼"):
            yield r"maintainer|/process/|submitting", "/usage$", 1.0
        elif asks("利用者向け|使用例|使い方"):
            yield "usage|howto|user-guide|admin-guide", "maintainer-profile", 0.65
        if asks("統計|カウンタ|集計値"):
            yield r"statistic|stats|counter", "", 0.85
        if asks("アクセス制御|権限を制限|保護ポリシー"):
            yield "/security/|/lsm/", "", 0.7
    elif host == "docs.docker.com":
        yield from command_conditions(query)
        if asks("練習|チュートリアル|実習|入門|初めて"):
            yield r"getting-?started|quickstart|tutorial|workshop", "/reference/cli/", 1.15
        if asks("クラウド") and asks("ビルド|ビルダー"):
            yield "/build-cloud", "", 0.9
        if asks("移行|切り替えたい|移し替"):
            yield "migrat|transition", "", 0.85
        if asks("リポジトリ") and asks("共同作業|非公開|アクセス権|組織|所有者"):
            yield "/repos?/|/repositories/|/access$", "/reference/cli/", 0.65
        if asks("管理画面|画面から|画面上|画面で|コマンド.*使わず") and not asks("画面.*使わず"):
            yield "/desktop/use-desktop/|-web(?:/|$)", "/reference/cli/|-cli(?:/|$)|-api(?:/|$)", 1.2
        elif asks("コマンドで|コマンドから|画面.*使わず|端末から.*一覧"):
            yield "/reference/cli/|-cli(?:/|$)", "/desktop/use-desktop/|-web(?:/|$)", 0.95
        elif asks("エンドポイント|アプリから.*呼び出|呼び出し先"):
            yield "-api(?:/|$)|/api(?:/|-reference)|/reference/api", "-web(?:/|$)|/reference/cli/", 0.9
        if asks("課金|料金|決済|代金|支払い|請求"):
            yield "billing|payment|pricing|invoice", "", 0.85
        elif asks("設定値|構成ファイル|設定ファイル|既定の設定"):
            yield "configur|/settings", "/billing/", 0.7
        local = asks("手元|ローカル|自分の端末")
        cloud = asks("クラウド|遠隔")
        if local and not cloud:
            yield "/local(?:/|$)", "/cloud(?:/|$)", 0.65
        elif cloud and not local:
            yield "/cloud(?:/|$)", "/local(?:/|$)", 0.65
        if asks("変遷|どう変わ|歴史"):
            yield "/history$", "", 1.0


def evidence(query, host, rows):
    return evaluate(host, rows, conditions(query, host))


def contrast(query, host, rows):
    """Give explicit constraints more weight when combining two learned scores."""
    rules = [*conditions(query, host), *opposites(query, host)]
    return [2.2 * v for v in evaluate(host, rows, rules)]


def evaluate(host, rows, patterns):
    rules = [(re.compile(yes) if yes else None, re.compile(no) if no else None, weight) for yes, no, weight in patterns]
    if not rules:
        return [0.0] * len(rows)
    out = []
    for row in rows:
        path = row.get("path") or urlsplit(row["url"]).path
        path = "/" + path.strip("/").lower().removesuffix(".html")
        parts = [path]
        if host == "doc.rust-lang.org":
            # Use only the declared creator, not arbitrary methods in usage examples.
            parts.extend([row.get("creator", "").lower(), row.get("method", "").split("->", 1)[0].lower()[:120]])
        value = 0.0
        for yes, no, weight in rules:
            if yes and any(yes.search(p) for p in parts):
                value += weight
            elif no and any(no.search(p) for p in parts):
                value -= weight
        out.append(max(-3.5, min(3.5, value)))
    return out


def opposites(query, host):
    """Resolve distinctions that can be lost when a model scores two very similar passages."""

    def asks(pattern):
        return re.search(pattern, query)

    if host in {"doc.rust-lang.org", "numpy.org"} and asks("ビット|論理|演算子"):
        exclusive = asks("排他的|排他和|片方だけ|一方だけ|どちらかだけ")
        either = asks("論理和|どちらか|片方でも|一方でも|いずれか|少なくとも一方")
        both = asks("論理積|両方|どちらも|共に立")
        key = "xor" if exclusive else "or" if either else "and" if both else ""
        if key:
            yield (
                rf"(?:bitwise_|bit|logical_){key}(?:assign)?$",
                r"(?:bitwise_|bit|logical_)(?:xor|or|and)(?:assign)?$",
                1.0,
            )
    if host == "doc.rust-lang.org":
        if asks("ポインタ"):
            writable = asks("可変|書き込め|書き込み用|書き換え可能")
            shared = asks("不変|読み取り(?:専用|用)|定数ポインタ|書き込めな|変更できな|可変で(?:は)?な")
            mutable = r"/ptr/(?:fn|struct)\.\w*(?:_mut|mutptr)$"
            if shared:
                yield "", mutable, 0.85
            elif writable:
                yield mutable, "", 0.85
        if asks("文字列") and asks("検索|一致|マッチ"):
            paired = r"\.r?matchindices$"
            text_only = r"\.r?matches$"
            if asks("(?:位置|添字|インデックス)(?:を)?(?:除|含めず|不要|は不要)|部分(?:文字列)?(?:だけ|のみ)"):
                yield text_only, paired, 0.95
            elif asks("位置|添字|インデックス|オフセット"):
                yield paired, text_only, 0.95
        if asks("スライス|部分列") and asks("幅|ずら|重な|滑ら|窓"):
            if asks("固定長(?:の)?配列|配列として|コンパイル時"):
                yield r"\.arraywindows$", r"\.windows$", 0.85
            elif asks("実行時|動的に|部分スライス|部分列を返"):
                yield r"\.windows$", r"\.arraywindows$", 0.85
        if asks("ポインタ|メモリ|領域|範囲") and asks("複製|コピー|転送|入れ替"):
            disjoint = asks("重な(?:らな|りがな|りのな|らず)|重複しな|非重複|互いに素")
            if disjoint:
                yield r"_nonoverlapping$", r"\.(?:copy|swap)$", 1.1
            elif asks("重な|重複|オーバーラップ"):
                yield r"\.(?:copy|swap)$", r"_nonoverlapping$", 1.1
        if asks("十六進|指数表記|書式|フォーマット"):
            if asks("小文字") and not asks("大文字"):
                yield r"\.lower(?:hex|exp)$", r"\.upper(?:hex|exp)$", 1.0
            elif asks("大文字") and not asks("小文字"):
                yield r"\.upper(?:hex|exp)$", r"\.lower(?:hex|exp)$", 1.0
        if asks("演算子|左辺") and asks("代入|更新|上書|書き戻|その場で") and not asks("代入しな|変更せず"):
            yield r"assign$", r"/trait\.(?:bit\w+|add|sub|div|mul|rem|shr|shl)$", 0.85
        if asks("エスケープ|特殊文字"):
            if asks("文字列"):
                yield r"/str/", r"/(?:char|ascii)/", 0.9
            elif asks("一文字を|一つの文字"):
                yield r"/char/", r"/str/", 0.9
    elif host == "numpy.org":
        if asks("マスク") and asks("判定|見分け|確認|かを調べ|かどうか"):
            array = r"\.ma\.(?:ismaskedarray|isma)$"
            hidden = r"\.ma\.is_masked$"
            if asks("マスク(?:付き|された|を持つ)(?:の)?配列(?:の型)?(?:か|である|なのか)|インスタンス"):
                yield array, hidden, 1.0
            elif asks("マスクされた(?:要素|値)|隠(?:れて|された)|一つでも|少なくとも一つ"):
                yield hidden, array, 1.0
        if asks("フーリエ|周波数領域|周波数成分"):
            if asks("二次元|二つの軸|二軸|縦横"):
                yield "fft2$", "fft[n]?$", 1.0
            elif asks("多次元|複数の軸|三次元|任意の軸数"):
                yield "fftn$", "fft2?$", 1.0
            elif asks("一次元|単一の軸"):
                yield "fft$", "fft[2n]$", 0.9
        if asks("一致|同じ|同一|等しい|比較") and asks("級数|区間|定義域|多項式"):
            if asks("写した先|対応先|出力区間|変換後|移した先"):
                yield r"\.has_samewindow$", r"\.has_samedomain$", 1.0
            elif asks("定義域|入力区間|変換前|写像元"):
                yield r"\.has_samedomain$", r"\.has_samewindow$", 1.0
        if asks("配列(?:の各要素|の値)?を指数|配列.*を指数として|配列乗"):
            yield r"\.__rpow__$", r"\.__pow__$", 1.0
    elif host == "developer.mozilla.org" and asks("スクロール|座標|せん断|行列|傾き|軸"):
        x = asks("横軸|横方向|水平方向|左右方向")
        y = asks("縦軸|縦方向|垂直方向|上下方向")
        if bool(x) != bool(y):
            # Match properties or methods with X/Y as the axis, never words ending in 'y'.
            root = r"/(?:skew|scroll|page|screen|client|offset|movement|radius|rotation|translate|scale)"
            a, b = ("x", "y") if x else ("y", "x")
            yield root + a + r"(?:offset|self)?$", root + b + r"(?:offset|self)?$", 0.95
    elif host == "developer.mozilla.org" and asks("接頭辞|名前空間"):
        if asks("接頭辞(?:を除|を取り除|なし|抜き|がない)|ローカル名"):
            yield "/localname$", "/prefix$", 1.0
        elif asks("接頭辞(?:のみ|だけ|を知|を得|を取得)"):
            yield "/prefix$", "/localname$", 1.0


def manual_signals(query):
    """Use the Docker guide section as context without choosing a specific command or API."""
    agent = re.search("エージェント|自律型|自律的", query)
    sandbox = re.search("サンドボックス|隔離環境|隔離された環境|分離環境", query)
    if sandbox:
        yield r"^/sandboxes(?:-(?:web|api|cli))?(?:/|$)", "", 1.1
    if re.search("アシスタント|対話型の支援|会話で操作", query):
        yield r"^/ai/gordon(?:/|$)", "", 1.2
    if (agent or sandbox) and re.search("ポリシー|組織.*(?:規則|ルール|制限)|監査ログ", query):
        yield r"^/ai-governance(?:/|$)", "", 1.0
    if re.search("(?:強化|堅牢化|ハードニング).{0,12}(?:イメージ|パッケージ|チャート)", query):
        yield r"/dhi(?:/|$)", "", 1.1
    # Schema definitions describe the protocol. Keep them available when an API is requested.
    if re.search("画面|導入方法|手順|対話的", query) and not re.search(
        "エンドポイント|応答|スキーマ|引数|呼び出|API", query, re.I
    ):
        yield "", r"^/reference/api/", 0.8
