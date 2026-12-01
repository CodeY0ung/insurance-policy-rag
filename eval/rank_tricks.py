"""Run 18: LLM 없이 순위를 바꾸는 두 가지를 저장된 리랭커 점수로 비교한다 (기준: G + KURE-nano + depth 40 + arctic 교체).

  HF_HUB_OFFLINE=1 RAG_DEVICE=cpu RAG_EMBED_DEVICE=cpu .venv\\Scripts\\python.exe -I -X utf8 eval\\rank_tricks.py
(1) 점수 섞기: 최종 점수 = (1-a) * 리랭커 점수 + a * arctic 유사도 (둘 다 후보 안에서 평균 0, 표준편차 1로 맞춘 값)
(2) 제출 창 선택: 단위마다 리랭커 점수가 가장 높은 창(기준) 대신 다른 규칙
대회 질문과 확인용 문항은 읽지 않는다.
"""
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

EVAL = Path(__file__).resolve().parent
sys.path.insert(0, str(EVAL))
sys.path.insert(0, str(EVAL.parent / "contest"))
import rag  # noqa: E402
import rerank_eval  # noqa: E402
import scorer  # noqa: E402
import tree_pipeline  # noqa: E402
import tune  # noqa: E402

SETS = [("v4", EVAL / "v4" / "set.json"), ("image_tune", EVAL / "v3" / "image_tune.json"), ("dev", EVAL / "v2" / "dev.json")]
ALPHAS = (0.1, 0.2, 0.3, 0.5)
WINDOWS = ("best", "first", "longest_near_best", "mean_score")


def zscore(values):
    values = np.asarray(values, dtype=np.float64)
    spread = values.std()
    return (values - values.mean()) / spread if spread > 0 else values * 0


def main():
    from sentence_transformers import CrossEncoder
    holder = {}

    def reranker():
        if "m" not in holder:
            print("캐시에 없는 쌍이 있어 KURE-nano를 불러옵니다", flush=True)
            holder["m"] = CrossEncoder(rerank_eval.KURE[0], revision=rerank_eval.KURE[1], device=rag.DEVICE,
                                       max_length=512, local_files_only=True)
        return holder["m"]

    rag.reranker = reranker
    cache = rerank_eval.read(rerank_eval.KURE_CACHE)
    system = tree_pipeline.TreePipeline(depth=40, dense="arctic", **{k: True for k in tree_pipeline.OPTIONS})

    def score(query, window):
        return cache[hashlib.sha1(f"{query}\x00{window['scored']}".encode("utf-8")).hexdigest()]

    def assemble(order, chosen_windows):
        picked = []
        for n in order:
            window = chosen_windows[n]
            if any(window["text"] == c["text"] and window["rider"] == c["rider"] for c in picked):
                continue
            if tree_pipeline.duplicate(window, picked):
                continue
            picked.append(window)
            if len(picked) == 5:
                break
        return picked

    result = {}
    for name, path in SETS:
        items = json.loads(path.read_text(encoding="utf-8"))
        ranks = {}
        for number, item in enumerate(items, 1):
            query = item["question"]
            system.search(query, 5, cache)  # 캐시에 없는 쌍을 채운다
            ids = system.pool(query)
            vector = system._arctic_model.encode(["query: " + query], normalize_embeddings=True, show_progress_bar=False)[0]
            dense = zscore([float(system._arctic[i] @ vector) for i in ids])
            per_unit = [[score(query, w) for w in system.chunks[i]["windows"]] for i in ids]

            def choose(rule):
                windows, scores = [], []
                for i, values in zip(ids, per_unit):
                    options = system.chunks[i]["windows"]
                    best = int(np.argmax(values))
                    if rule == "first":
                        pick, value = 0, values[0]
                    elif rule == "longest_near_best":
                        near = [n for n, v in enumerate(values) if v >= values[best] - 0.5]
                        pick = max(near, key=lambda n: len(options[n]["text"]))
                        value = values[best]
                    elif rule == "mean_score":
                        pick, value = best, float(np.mean(values))
                    else:
                        pick, value = best, values[best]
                    windows.append(options[pick])
                    scores.append(value)
                return windows, scores

            def rank_for(rule, alpha):
                windows, scores = choose(rule)
                final = (1 - alpha) * zscore(scores) + alpha * dense if alpha else np.asarray(scores)
                order = sorted(range(len(ids)), key=lambda n: (-final[n], n))
                return scorer.first_hit_rank(item, assemble(order, windows))

            ranks.setdefault("기준", {})[item["id"]] = rank_for("best", 0)
            for alpha in ALPHAS:
                ranks.setdefault(f"섞기 a={alpha}", {})[item["id"]] = rank_for("best", alpha)
            for rule in WINDOWS[1:]:
                ranks.setdefault(f"창 {rule}", {})[item["id"]] = rank_for(rule, 0)
            if number % 50 == 0 or number == len(items):
                print(f"  {name} {number}/{len(items)}", flush=True)
        base = ranks["기준"]
        result[name] = {}
        for label, values in ranks.items():
            summary = scorer.summarize(values.values())
            diff = [tune.rr(values[k]) - tune.rr(base[k]) for k in base]
            low, high = tune.interval(diff) if label != "기준" else (0.0, 0.0)
            result[name][label] = {**summary, "delta": sum(diff) / len(diff), "ci": [low, high], "ranks": values}
            print(f"{name} {label}: MRR@5 {summary['mrr@5']:.4f} Hit@1 {summary['hit@1']:.4f} Hit@5 {summary['hit@5']:.4f}"
                  + ("" if label == "기준" else f" | {sum(diff) / len(diff):+.4f} [{low:+.4f}, {high:+.4f}] 오름 "
                     f"{sum(d > 0 for d in diff)} / 내림 {sum(d < 0 for d in diff)}"), flush=True)
        (EVAL / "runs" / "rank_tricks.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    if "m" in holder:
        rerank_eval.KURE_CACHE.write_text(json.dumps(cache), encoding="utf-8")


if __name__ == "__main__":
    main()
