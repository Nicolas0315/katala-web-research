"""Build two local purpose representations per document without query logs."""

import json
import re
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

import numpy as np
from embed import encode
from transformers import AutoModel, AutoTokenizer

from katala_web_research.shortlist import LEX, WORDS

LEXICON = {k: v[0] for group in LEX for k, v in group.items()}
LEXICON.update({k: v[0] for k, *v in WORDS})
LEXICON.update(
    dict(
        rm="削除",
        ls="一覧",
        compute="計算",
        returns="取得",
        create="作成",
        calculate="計算",
        install="導入",
        reset="リセット",
        delete="削除",
        remove="削除",
        write="書き込み",
        read="読み込み",
        get="取得",
        convert="変換",
        default="既定",
        add="追加",
        find="検索",
        set="設定",
        replace="置換",
        change="変更",
        show="表示",
        start="開始",
        stop="停止",
        object="オブジェクト",
        method="メソッド",
        class_="クラス",
        property="プロパティ",
        process="プロセス",
        open="開く",
        close="閉じる",
        load="読み込み",
        save="保存",
        update="更新",
        test="テスト",
        call="呼び出し",
        encode="符号化",
        decode="復号",
        copy="コピー",
        split="分割",
        join="結合",
        order="順序",
        sort="並べ替え",
        print="出力",
        run="実行",
        build="ビルド",
        filter="絞り込み",
        random="乱数",
        distribution="分布",
        sample="標本",
        mean="平均",
        standard="標準",
        normal="正規",
        draw="生成",
        uniform="一様",
        module="モジュール",
        device="デバイス",
        driver="ドライバ",
        kernel="カーネル",
        format="書式",
        convertible="変換可能",
        reference="参照",
        length="長さ",
        range="範囲",
        valid="有効",
        sum="合計",
        number="数値",
        complex="複素数",
        decimal="小数",
        power="累乗",
        multiply="乗算",
        divide="除算",
        left="左",
        right="右",
        top="上",
        bottom="下",
        before="前",
        after="後",
        first="最初",
        last="最後",
        max="最大",
        min="最小",
    )
)


def goals(url, desc):
    leaf = unquote(urlsplit(url).path).rstrip("/").removesuffix(".html").split("/")[-1]
    text = re.sub("([a-z])([A-Z])", r"\1 \2", leaf + " " + desc[:180])
    words = re.findall("[a-z]+", text.lower())
    keys = list(dict.fromkeys(LEXICON.get(w) or LEXICON.get(w.removesuffix("s")) for w in words))
    translated = [k for k in keys if k]
    jp = re.findall("[一-龥ァ-ヶー]{2,}", desc[:150])
    terms = list(dict.fromkeys(translated + jp))
    action = next((LEXICON[w] for w in words if w in LEX[1] and w in LEXICON), None)
    if action and action in terms:
        terms.remove(action)
    target = "・".join(terms[:6]) or leaf
    return [
        target + "の" + (action or "使い方") + "を知りたい",
        " ".join(terms[:10]) + " で" + (action or "操作") + "する方法 " + desc[:85],
    ]


if __name__ == "__main__":
    model, root = map(Path, sys.argv[1:])
    rows = sorted((u, goals(u, d)) for u, d, *_ in json.loads((root / "e5/purpose.json").read_text()))
    (root / "neural/goals.json").write_text(json.dumps(rows, ensure_ascii=False))
    t = AutoTokenizer.from_pretrained(model, local_files_only=True)
    m = AutoModel.from_pretrained(model, local_files_only=True, attn_implementation="eager").eval().half().to("mps")
    texts = ["検索文書: " + s for u, goals_ in rows for s in goals_]
    vectors = []
    for i in range(0, len(texts), 128):
        vectors.append(encode(m, t, texts[i : i + 128]))
        if i % 4096 == 0:
            print(i, flush=True)
    v = np.vstack(vectors).reshape(len(rows), 2, -1)
    assert np.isfinite(v).all()
    np.savez(root / "neural/goals.npz", urls=[u for u, _ in rows], vectors=v)
