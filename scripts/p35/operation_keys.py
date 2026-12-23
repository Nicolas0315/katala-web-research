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
        bits = [w for text, w in WIDTHS if text + "ビット" in q]
        if "ポインタ" in q and ("幅" in q or "サイズ" in q):
            bits.append("size")
        if len(bits) == 1:
            elem = ("u" if unsigned else "i") + bits[0]
            if re.search("ゼロ.*(?:取ら|許さ|以外|なら)|非ゼロ", q):
                return "type.nonzero" + elem
            if re.search("不可分|アトミック|原子的", q):
                return "type.atomic" + elem
            if "整数型" in q:
                return "primitive." + elem
    constant = single(q, FLOAT)
    if constant:
        return "constant." + constant
    return single(q, LANG)


def key(query, host):
    if re.search("ではなく|以外の|の代わりに", query):
        return ""
    if host == "doc.rust-lang.org":
        return rust_symbol(query)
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
        out.setdefault(last, []).append(i)
        if host == "docs.docker.com":
            out.setdefault("/".join(path.split("/")[-2:]), []).append(i)
    return {k: v for k, v in out.items() if 0 < len(v) <= 32}


def matches(query, host, rows):
    token = key(query, host)
    if not token:
        return [0.0] * len(rows)
    sep = "." if host == "numpy.org" else "/"
    return [float(r["url"].lower().rstrip("/").removesuffix(".html").endswith(sep + token)) for r in rows]
