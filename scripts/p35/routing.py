"""Route Japanese goals without a product name using models fitted on past data only."""

import argparse
import json
import re
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit

import numpy as np
from indexing import HOSTS, checksum
from ranking import Index, best

PRODUCTS = dict(zip(HOSTS, ("NumPy", "Rust", "Linux", "Docker", "JavaScript"), strict=True))
PREFIX = re.compile(r"^(?:NumPy|Rust|Docker|Linux|JavaScript|CSS|MDN)[でのを]?", re.I)


def include_kernel(routes, query):
    """Only fill a spare route for a reader-side concurrency goal."""
    from katala_web_research.parallel_terms import positive

    if len(routes) >= 2 or any(h == "docs.kernel.org" for h, _ in routes):
        return routes
    goal = positive(query)
    if re.search(r"(?<![A-Za-z0-9_])(?:Rust|Mutex|RwLock|Arc)(?![A-Za-z0-9_])|トレイト|借用|所有権", goal, re.I):
        return routes
    if re.search(
        r"(?<![A-Za-z0-9_])RCU(?![A-Za-z0-9_])|(?=.*(?:読み手|読み取り側|並行更新))(?=.*(?:連結リスト|共有ポインタ|猶予期間|解放))",
        goal,
        re.I,
    ):
        return [*routes, ("docs.kernel.org", 2.0 if routes else 0.0)]
    return routes


def tokens(q):
    q = re.sub("[a-z0-9]+", " ", PREFIX.sub("", q).lower())
    return sorted({q[i : i + n] for n in (1, 2, 3, 4) for i in range(len(q) - n + 1) if " " not in q[i : i + n]})


def fit_words(generated, history, *, classes=HOSTS):
    """Fit a balanced linear classifier over subwords, keeping only aggregate weights."""
    from scipy.optimize import minimize
    from scipy.sparse import csr_matrix
    from scipy.special import softmax

    training = generated + history
    terms = [tokens(q) for q, _ in training]
    counts = Counter(t for row in terms for t in row)
    vocabulary = {k: i for i, k in enumerate(sorted(k for k, n in counts.items() if n >= 3))}
    idf = np.log(1 + len(terms) / np.array([counts[k] for k in vocabulary])) ** 0.65
    ids, starts = [], [0]
    for row in terms:
        ids.extend(vocabulary[t] for t in row if t in vocabulary)
        starts.append(len(ids))
    x = csr_matrix((idf[ids], ids, starts), shape=(len(terms), len(vocabulary)))
    x = x.multiply(1 / np.sqrt(x.multiply(x).sum(axis=1) + 1e-6)).tocsr()
    labels = [classes.index(h) for _, h in training]
    y = np.eye(len(classes))[labels]
    # Historical requests are less repetitive than auto-generated descriptions.
    weight = np.r_[np.ones(len(generated)), np.full(len(history), 20.0)][:, None]
    mass = (y * weight).sum(axis=0)
    if not len(generated) or (mass == 0).any():
        raise ValueError("Each documentation family needs examples")
    weight *= (len(generated) / len(classes)) / mass[labels, None]

    def objective(v):
        probability = softmax(x @ v.reshape(-1, len(classes)), axis=1)
        loss = -np.sum(weight * y * np.log(probability + 1e-12)) + 0.025 * (v @ v)
        grad = x.T @ (weight * (probability - y))
        return float(loss), np.asarray(grad).ravel() + 0.05 * v

    result = minimize(
        objective, np.zeros(x.shape[1] * len(classes)), jac=True, method="L-BFGS-B", options=dict(maxiter=55)
    )
    if not np.isfinite(result.fun) or (not result.success and result.status != 1):
        raise ValueError("Route training failed")
    return dict(
        words=np.array(list(vocabulary)),
        idf=idf.astype(np.float32),
        coef=result.x.reshape(-1, len(classes)).astype(np.float32),
    )


def fit_scope(requests, background):
    """Fit a single class-balanced ridge score for domain abstention."""
    if not len(requests) or not len(background):
        raise ValueError("Missing routing examples")
    x = np.vstack([background, requests])
    weights = np.r_[np.ones(len(background)), np.full(len(requests), len(background) / len(requests))]
    y = np.r_[-np.ones(len(background)), np.ones(len(requests))]
    return np.linalg.solve((x.T * weights) @ x + 0.4 * np.eye(x.shape[1]), x.T @ (weights * y)).astype(np.float32)


def build(root, encoder, training, background):
    from encoding import Encoder
    from train import examples

    rank = json.loads((root / "ranking.json").read_text())
    if checksum(training) != rank["training"] or checksum(root / "index.json") != rank["index"]:
        raise ValueError("Use the same index and training set as the ranking model")
    index = Index.load(root, encoder.name)
    requests, _, _ = examples(index, json.loads(training.read_text()))
    history = [(PREFIX.sub("", r.query), r.host) for r in requests]
    generated = [(q, urlsplit(row["url"]).hostname) for row in index.rows for q in row["intents"]]
    params = fit_words(generated, history)
    model = Encoder(encoder)
    model.prepare_inference()
    v = np.vstack([model.queries([q for q, _ in history[i : i + 4]]) for i in range(0, len(history), 4)])
    controls = json.loads(background.read_text())
    if not isinstance(controls, dict) or set(controls) != {"everyday", "other"}:
        raise ValueError("Expected everyday and other technical controls")
    heads = []
    used = {q for q, _ in history}
    for key in ("everyday", "other"):
        negatives = controls[key]
        if (
            not isinstance(negatives, list)
            or not negatives
            or any(not isinstance(q, str) or not q.strip() or len(q) > 500 for q in negatives)
            or len(set(negatives)) != len(negatives)
            or used.intersection(negatives)
        ):
            raise ValueError("Invalid background queries")
        used.update(negatives)
        negative_vectors = np.vstack([model.queries(negatives[i : i + 4]) for i in range(0, len(negatives), 4)])
        heads.append(fit_scope(v, negative_vectors))
    scope = np.column_stack(heads)
    labels = np.eye(len(HOSTS))[[HOSTS.index(h) for _, h in history]]
    if (labels.sum(0) == 0).any():
        raise ValueError("Each family needs historical queries")
    named = np.vstack([model.queries([r.query for r in requests[i : i + 4]]) for i in range(0, len(requests), 4)])
    delta = named - v
    shifts = np.stack([delta[column.astype(bool)].mean(0) for column in labels.T])
    mean = v.mean(0)
    v -= mean
    dense = np.linalg.solve(v.T @ v + 0.8 * np.eye(v.shape[1]), v.T @ labels)
    saved = root / "routing.npz"
    np.savez(saved, **params, scope=scope, shifts=shifts, mean=mean, dense=dense.astype(np.float32))
    info = dict(
        version=3,
        background=checksum(background),
        hosts=HOSTS,
        index=rank["index"],
        training=rank["training"],
        routing=checksum(saved),
    )
    (root / "routing.json").write_text(json.dumps(info, indent=2) + "\n")


def scope_bonus(query):
    # Explicit technical context can outweigh shared words such as "task" and "thread".
    indicators = (
        "ルジャンドル|ラゲール|エルミート|チェビシェフ|レコード配列|多項式|級数|三角関数|正弦|余弦|正接|多次元配列|マスク配列|構造化配列|配列の要素|配列の形状|係数の配列|行列式",
        "不可分に|符号付き.*ビット整数|型別名|型の別名|可変な参照|所有権|借用|反復子|トレイト|可変参照|イテレータ|クロージャ",
        "入力機器.*レポート|電子楽器.*演奏|利用者空間|タッチパネル.*指|組み込み音声|電源管理|割り込みコントローラ|仮想マシン|入出力機器|カーネル|デバイスドライバ|起動パラメータ|ファイルシステムのマウント|デバイスマッパー|ブロックデバイス",
        "隔離作業環境|永続ボリューム|デスクトップ版|コンテナ|イメージ[をの]ビルド|ビルドキャッシュ|イメージの脆弱性",
        "スタイル宣言|スタイルシート|描画用のキャンバス|ウェブページ|ブラウザ|サービスワーカー|ウェブアプリ|イベントリスナー|オブジェクトストア",
    )
    values = np.array([bool(re.search(p, query)) for p in indicators])
    # A web application can be the workload of a container.
    if "コンテナ" in query and "ウェブアプリ" in query and not re.search("ブラウザ|イベント|スタイル", query):
        values[-1] = False
    return (7.0 if values.sum() == 1 else 3.5) * values


def supported(query, domain, specialist, peak):
    """Short generic requests must have strong technical context of their own."""
    brief = min(1.0, max(0.0, (20 - len(query.strip())) / 8))
    support = 5.0 * (peak - 0.60)
    return (
        peak >= 0.47
        and domain + (1 - brief) * max(0.0, support) >= 0.10 + 0.4 * brief
        and specialist + 0.5 * domain + support >= -0.60
    )


class Router:
    def __init__(self, root, index, rank):
        info = json.loads((root / "routing.json").read_text())
        path = root / "routing.npz"
        if not re.fullmatch("[a-f0-9]{64}", str(info.get("background"))) or info != dict(
            version=3,
            background=info.get("background"),
            hosts=list(HOSTS),
            index=rank["index"],
            training=rank["training"],
            routing=checksum(path),
        ):
            raise ValueError("Incompatible routing weights")
        if set(index.shards) != set(HOSTS):
            raise ValueError("Missing documentation family")
        width = next(iter(index.shards.values())).vectors[0].shape[1]
        with np.load(path, allow_pickle=False) as f:
            words = f["words"].tolist()
            self.words = {k: i for i, k in enumerate(words)}
            self.scope = f["scope"]
            self.shifts = f["shifts"]
            self.competitors = None
            self.scopes = None
            self.by_family = [index.shards[h].indices for h in HOSTS]
            self.idf, self.coef, self.mean, self.dense = (f[k] for k in ("idf", "coef", "mean", "dense"))
        shapes = [
            (len(words),),
            (len(words), len(HOSTS)),
            (width,),
            (width, len(HOSTS)),
            (len(HOSTS), width),
            (width, 2),
        ]
        if (
            not words
            or len(words) != len(self.words)
            or (self.idf <= 0).any()
            or any(
                m.shape != shape or not np.isfinite(m).all()
                for m, shape in zip(
                    (self.idf, self.coef, self.mean, self.dense, self.shifts, self.scope), shapes, strict=True
                )
            )
        ):
            raise ValueError("Invalid routing weights")

    def shift(self, host):
        return 0.5 * self.shifts[HOSTS.index(host)]

    def shift_norm(self, host, embedding):
        # Restore part of the lost domain context for retrieval. Keep the unmodified
        # embedding for the routing decision and the final focused comparisons.
        value = embedding + self.shift(host)
        norm = np.linalg.norm(value)
        if not np.isfinite(norm) or norm < 1e-6:
            raise ValueError("Invalid domain-adjusted embedding")
        return norm

    def choose(self, query, embedding, scores, goals=None):
        if goals is None:
            ids = [self.words[t] for t in tokens(query) if t in self.words]
            if not ids:
                return []
            weights = self.idf[ids]
            lex = weights @ self.coef[ids] / np.sqrt(weights @ weights + 1e-6)
            dense = (embedding - self.mean) @ self.dense
        # Nearest passages and agreement among the five best in each view.
        peaks = np.array(
            [[(s.max() + np.partition(s, -min(5, len(s)))[-5:].mean()) * 0.5 for s in scores[h]] for h in HOSTS]
        )
        bonus = scope_bonus(query)
        if goals is not None:
            from coverage_rules import action, module
            from operation_keys import key

            section = module(query)
            if section and not bonus.any():
                bonus[HOSTS.index("doc.rust-lang.org")] = 5
            from purpose_paths import docker_family

            branch = docker_family(query)
            if branch:
                bonus[HOSTS.index("docs.docker.com")] = 7
            if re.search("コンパイラ.*(?:ロック|静的検査)|ロック.*コンパイラ", query):
                bonus[HOSTS.index("docs.kernel.org")] = 3.5

            if (
                key(query, "doc.rust-lang.org")
                and not bonus.any()
                and re.search(
                    "型|ビット|符号|マクロ|予約語|構文|モジュール|コンパイル|定数|束縛|トレイト|他言語|戻り値|デバッグ",
                    query,
                )
            ):
                bonus[HOSTS.index("doc.rust-lang.org")] = 7
            target = action(query)
            if target:
                bonus[HOSTS.index(target[0])] += 6
            routes = self.scopes.choose(self, query, embedding, peaks, bonus, [goals[ids] for ids in self.by_family])
            if not routes and (target or section):
                return [(target[0] if target else "doc.rust-lang.org", 0.0)]
            if target and routes and all(h != target[0] for h, _ in routes):
                return [routes[0], (target[0], 2.0)]
            if len(routes) == 1 and re.search(
                "入力機器.*レポート|タッチパネル|音声機器|割り込み|周辺機器|デバイス|利用者空間|カーネル", query
            ):
                if routes[0][0] != "docs.kernel.org":
                    return [routes[0], ("docs.kernel.org", 2.0)]
            if section and len(routes) == 1 and routes[0][0] != "doc.rust-lang.org":
                return [routes[0], ("doc.rust-lang.org", 2.0)]
            if branch and routes and not any(host == "docs.docker.com" for host, _ in routes):
                return [routes[0], ("docs.docker.com", 2.0)]
            return include_kernel(routes, query)
        similarity = peaks @ np.array([20.0, 40.0, 20.0])
        if not bonus.any():
            # Let strong document matches rescue an ambiguous operation. Be conservative
            # when rejecting technical questions shared by different libraries.
            domain, specialist = embedding @ self.scope
            peak = peaks.mean(1).max()
            if not supported(query, domain, specialist, peak):
                return []
            if self.competitors is not None:
                from other_scope import outside

                if outside(query, peak, (self.competitors @ embedding).max(), specialist):
                    return []
        value = lex + 5 * dense + similarity + bonus
        if not np.isfinite(value).all():
            raise ValueError("Invalid routing scores")
        i, j = best(value, 2)
        margin = float(value[i] - value[j])
        return [(HOSTS[i], 0.0)] + ([(HOSTS[j], margin)] if margin < 5 else [])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    for name in ("root", "encoder", "training", "background"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    build(args.root, args.encoder, args.training, args.background)
