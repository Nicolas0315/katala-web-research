"""Resolve unambiguous Japanese operation fragments to existing archive symbols."""

import re

WIDTHS = (("百二十八", "128"), ("六十四", "64"), ("三十二", "32"), ("十六", "16"), ("八", "8"))
FLOAT = {
    "円周率": "pi",
    "円周一周|一周する角度": "tau",
    "自然対数の底|ネイピア": "e",
    "二の平方根|二の正の平方根": "sqrt_2",
    "無限大": "infinity",
    "機械イプシロン|機械精度": "epsilon",
}
OP = {
    "内積": "inner",
    "外積": "outer",
    "クロネッカー": "kron",
    "タイトルケース|単語の頭だけ大文字": "istitle",
    "小文字か|小文字だけ": "islower",
    "大文字か|大文字だけ": "isupper",
    "空白文字だけ": "isspace",
    "複素共役": "conjugate",
    "行列式": "det",
    "逆行列": "inv",
    "共分散": "cov",
    "標準偏差": "std",
    "中央値": "median",
    "(?<!共)分散": "var",
    "転置": "transpose",
    "累積和": "cumsum",
    "累積積": "cumprod",
    "ビット.*右": "bitwise_right_shift",
    "ビット.*左": "bitwise_left_shift",
}
LANG = {
    "型引数.*(?:制約|境界).*(?:まとめ|後|末尾)|ジェネリック.*制約.*まとめ": "keyword.where",
    "コンパイル単位.*(?:ルート|起点)|クレート.*ルート": "keyword.crate",
    "外部.*関数.*宣言|他言語.*関数.*呼び": "keyword.extern",
    "明示的.*キャスト|型.*キャスト": "keyword.as",
    "トレイトオブジェクト.*(?:動的|実行時)": "keyword.dyn",
    "戻り値.*(?:捨て|無視).*警告": "attribute.must_use",
    "関数を定義|関数を宣言": "keyword.fn",
    "基本ソフト.*(?:名|定数)|オペレーティングシステム.*名前": "constant.os",
    "所有権.*(?:移さず|移動せず).*借用": "primitive.reference",
    "列挙型を定義|列挙型を宣言": "keyword.enum",
    "変数を宣言|変数.*束縛": "keyword.let",
    "条件.*分岐|条件付き.*実行": "keyword.if",
    "トレイトを定義|トレイトを宣言": "keyword.trait",
    "複数.*パターン.*分岐": "keyword.match",
    "コンパイル.*(?:エラーに|失敗させ)": "macro.compile_error",
    "無条件.*繰り返|条件.*指定せず.*繰り返": "keyword.loop",
    "モジュール.*(?:取り込|別名で参照)|名前空間.*取り込": "keyword.use",
    "モジュール.*(?:宣言|定義)": "keyword.mod",
    "型.*別名.*定義": "keyword.type",
    "二つの.*(?:等しくな|異なる).*検査": "macro.assert_ne",
    "実装.*宣言|実装ブロック": "keyword.impl",
    "参照.*生存期間.*指定": "keyword.static",
    "文字列.*(?:連結|結合).*コンパイル時|コンパイル時.*文字列.*連結": "macro.concat",
    "ソース.*行番号|現在の行番号": "macro.line",
    "ソース.*列番号": "macro.column",
    "コンパイル時.*環境変数": "macro.env",
    "コンパイル時.*ファイル.*文字列": "macro.include_str",
    "コンパイル時.*バイト列": "macro.include_bytes",
    "到達しない.*(?:示|明示)": "macro.unreachable",
    "未実装.*(?:示|明示)": "macro.unimplemented",
    "標準エラー.*改行": "macro.eprintln",
    "標準出力.*改行.*(?:なし|付けず)": "macro.print",
    "条件.*(?:真|満た).*間.*(?:繰り返|ループ)": "keyword.while",
    "無限ループ": "keyword.loop",
    "繰り返し.*抜け|ループ.*抜け": "keyword.break",
    "ループ.*次の周": "keyword.continue",
    "式.*パターン.*(?:表明|検査|失敗)": "macro.assert_matches",
    "静的検査.*エラー|警告.*エラーに": "attribute.deny",
    "生ポインタの型": "primitive.pointer",
    "標準.*パス区切り.*文字列": "constant.main_separator_str",
}
DOCKER = {
    "停止|止めたい": "stop",
    "有効期限|残り時間|利用時間.*延長": "ttl",
    "バージョン|版を確認": "version",
    "ログを|ログの": "logs",
    "認可情報.*消|認可.*解除": "auth/rm",
    "認可を|認可する": "auth",
    "詳細情報|詳細を表示": "inspect",
    "不要.*一括|未使用.*掃除": "prune",
    "一覧|列挙": "ls",
    "概要.*手早く|簡易.*概要": "quickview",
    "独自設定.*削除": "customization/delete",
}


def single(q, rules):
    matches = {value for expr, value in rules.items() if re.search(expr, q)}
    return matches.pop() if len(matches) == 1 else ""


def rust_symbol(q):
    if re.search("標準エラー.*改行.*(?:なし|付けず|入れず|しない)", q):
        return "macro.eprint"
    if "符号付き" in q and "符号なし" in q:
        return ""
    if "外部関数" in q:
        code = single(
            q,
            {
                "倍精度": "double",
                "単精度": "float",
                "文字型": "char",
                "短整数": "short",
                "二重長整数": "longlong",
                "(?<!二重)長整数": "long",
            },
        )
        if not code and "整数" in q and "ビット" not in q and "長" not in q:
            code = "int"
        if code:
            return "type.c_" + ("u" if "符号なし" in q else "s" if code == "char" and "符号付き" in q else "") + code
    unsigned, signed = "符号なし" in q, "符号付き" in q
    if unsigned != signed:
        bits = [
            dict(WIDTHS)[m]
            for m in re.findall(r"(?<![一二三四五六七八九十百])(" + "|".join(dict(WIDTHS)) + ")ビット", q)
        ]
        if "ポインタ" in q and ("幅" in q or "サイズ" in q):
            bits.append("size")
        if len(bits) == 1:
            elem = ("u" if unsigned else "i") + bits[0]
            if re.search("ゼロ.*(?:取ら|許さ|以外|なら|できな|除|禁|拒|含ま|認めな)|非ゼロ", q):
                return "type.nonzero" + elem
            if re.search("不可分|アトミック|原子的", q):
                return "type.atomic" + elem
            if "整数型" in q:
                return "primitive." + elem
    constant = single(q, FLOAT)
    if constant:
        return "constant." + constant
    token = single(q, LANG)
    if token == "macro.assert_matches" and re.search("デバッグ|開発時のみ", q):
        return "macro.debug_assert_matches"
    return token


def key(query, host):
    if re.search("ではなく|以外の|の代わりに|停止せず|停止しな|削除せず|削除しな", query):
        return ""
    if host == "doc.rust-lang.org":
        from coverage_rules import module

        if re.search("他言語.*外部関数.*宣言", query):
            return "keyword.extern"
        symbol = rust_symbol(query)
        if symbol:
            return symbol
        section = module(query)
        return section + "/index" if section else ""
    if host == "numpy.org":
        return single(query, OP)
    if host == "docs.docker.com" and "サブコマンド" not in query:
        return single(query, DOCKER)
    return ""


def symbols(rows, host):
    out = {}
    for i, row in enumerate(rows):
        path = row["url"].lower().rstrip("/").removesuffix(".html")
        last = path.rsplit("/", 1)[-1]
        if host == "numpy.org":
            last = last.split(".")[-1]
        if host == "docs.docker.com" and "/cli/" not in path:
            continue
        if host == "doc.rust-lang.org" and last == "index" and "/std/" in path:
            out.setdefault(path.split("/std/", 1)[1], []).append(i)
        out.setdefault(last, []).append(i)
        if host == "docs.docker.com":
            out.setdefault("/".join(path.split("/")[-2:]), []).append(i)
    return {k: v for k, v in out.items() if 0 < len(v) <= 32}


def matches(query, host, rows):
    token = key(query, host)
    if not token:
        return [0.0] * len(rows)
    sep = "." if host == "numpy.org" else "/"
    if host == "docs.docker.com":
        return [float(command_match(query, token, r["url"])) for r in rows]
    return [float(r["url"].lower().rstrip("/").removesuffix(".html").endswith(sep + token)) for r in rows]


def command_match(q, token, url):
    if "/reference/cli/" not in url:
        return False
    parts = url.split("/reference/cli/", 1)[1].strip("/").split("/")
    if parts[-1] == "list" and token == "ls":
        parts[-1] = "ls"
    if not ("/" + "/".join(parts)).endswith("/" + token):
        return False
    if re.search("サンドボックス|隔離.*環境", q):
        if parts[0] != "sbx":
            return False
        if token in ("stop", "start", "ls", "logs", "rm"):
            subjects = [
                p
                for expr, p in (
                    ("常駐|デーモン", "daemon"),
                    ("ツール.*サーバー", "mcp"),
                    ("キット", "kit"),
                    ("テンプレート", "template"),
                    ("定期実行", "schedule"),
                    ("ボリューム", "volume"),
                )
                if re.search(expr, q)
            ]
            if not subjects:
                return len(parts) == 2
            return any(s in parts[:-1] for s in subjects)
    if "プロファイル" in q and "サーバー" not in q:
        return len(parts) > 1 and parts[-2] == "profile"
    return True
