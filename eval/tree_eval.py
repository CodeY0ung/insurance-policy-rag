"""Run 8: 문서 트리 구성을 하나씩 더하며 개발용 236문항으로 비교한다 (순서는 docs/run_log.md에 먼저 적었다).

  .venv\\Scripts\\python.exe -I -X utf8 eval\\tree_eval.py
대회 질문과 최종 확인용 문항은 읽지 않는다.
"""
import json
import shutil
import sys
import time
from pathlib import Path

EVAL = Path(__file__).resolve().parent
ROOT = EVAL.parent
sys.path.insert(0, str(EVAL))
sys.path.insert(0, str(ROOT / "contest"))
import tune  # noqa: E402
import pipeline  # noqa: E402
import scorer  # noqa: E402
import tree_pipeline  # noqa: E402

CACHE_PATH = pipeline.CACHE / "rerank_scores_tree.json"
STEPS = [
    ("B 문서 트리 + 제출 창", {}),
    ("C + 경로 머리말", {"path_prefix": True}),
    ("D + 표 행", {"table_rows": True}),
    ("E + 500자 청크 안전망", {"safety_net": True}),
    ("F + 후보 합집합", {"union": True}),
    ("G + Top-5 중복 제거", {"dedup": True}),
]


def run(system, items, cache):
    ranks, found, start = {}, {}, time.perf_counter()
    for item in items:
        found[item["id"]] = system.search(item["question"], 5, cache)
        ranks[item["id"]] = scorer.first_hit_rank(item, found[item["id"]])
    summary = scorer.summarize(ranks.values())
    for name, flag in (("rider_specified", True), ("rider_unspecified", False)):
        summary[name] = scorer.summarize([ranks[i["id"]] for i in items if i["rider_specified"] is flag])["mrr@5"]
    summary.update(ranks=ranks, seconds=time.perf_counter() - start,
                   short=sum(len(w["text"]) < 150 for r in found.values() for w in r))
    return summary


def holds(item, windows):
    return any(scorer.first_hit_rank(item, [w]) for w in windows)


def diagnose(system, items, ranks, is_tree):
    """상한(근거를 담은 제출 글이 있는 문항 수)과 실패 단계."""
    everything = system.all_windows() if is_tree else system.chunks
    possible = {i["id"]: holds(i, everything) for i in items}
    stages = {"담은 글 없음": 0, "후보에 없음": 0, "후보에 있으나 Top-5 밖": 0}
    pooled = 0
    for item in items:
        if is_tree:
            ids = system.pool(item["question"])
            candidates = [w for n in ids for w in system.chunks[n]["windows"]]
        else:
            ids = system.candidates(item["question"], 20)
            candidates = [system.chunks[n] for n in ids]
        inside = holds(item, candidates)
        pooled += inside
        if ranks[item["id"]] is None:
            key = "담은 글 없음" if not possible[item["id"]] else \
                "후보에 있으나 Top-5 밖" if inside else "후보에 없음"
            stages[key] += 1
    return {"ceiling": sum(possible.values()), "in_pool": pooled, "failures": stages,
            "impossible": [k for k, v in possible.items() if not v]}


def compare(items, new, old):
    diff = [tune.rr(new["ranks"][i["id"]]) - tune.rr(old["ranks"][i["id"]]) for i in items]
    low, high = tune.interval(diff)
    gained = sum(not old["ranks"][k] and bool(new["ranks"][k]) for k in old["ranks"])
    lost = sum(bool(old["ranks"][k]) and not new["ranks"][k] for k in old["ranks"])
    decision = "개선" if low > 0 else "악화" if high < 0 else "판단 불가"
    return {"delta": sum(diff) / len(diff), "ci": [low, high], "gained": gained, "lost": lost, "decision": decision}


def show(name, summary, extra):
    print(f"{name}: MRR@5 {summary['mrr@5']:.4f}  Hit@1 {summary['hit@1']:.4f}  Hit@5 {summary['hit@5']:.4f} | "
          f"특약 지정 {summary['rider_specified']:.3f} 미지정 {summary['rider_unspecified']:.3f} | 검색 단위 "
          f"{summary['units']} | 상한 {extra['ceiling']} 후보 안 {extra['in_pool']} | 실패 {extra['failures']} "
          f"({summary['seconds']:.0f}초)", flush=True)


def main():
    items = tune.load("dev")
    if not CACHE_PATH.exists() and tune.CACHE_PATH.exists():
        shutil.copy(tune.CACHE_PATH, CACHE_PATH)  # 같은 모델의 (질문, 글) 점수라 그대로 다시 쓸 수 있다
    cache = json.loads(CACHE_PATH.read_text(encoding="utf-8")) if CACHE_PATH.exists() else {}
    selected = json.loads((EVAL / "runs" / "tuning.json").read_text(encoding="utf-8"))["selected"]
    rows, options = [], {}
    for name, change in [("A 현재 채택 구성", None)] + STEPS:
        if change is None:
            system = pipeline.Pipeline(**selected)
            config = selected
        else:
            options = {**options, **change}
            system = tree_pipeline.TreePipeline(**options)
            config = dict(options)
        summary = run(system, items, cache)
        summary["units"] = len(system.chunks)
        extra = diagnose(system, items, summary["ranks"], change is not None)
        row = {"name": name, "config": config, **summary, **extra}
        show(name, summary, extra)
        if rows:
            for label, base in (("vs_prev", rows[-1]), ("vs_A", rows[0])):
                row[label] = compare(items, row, base)
                c = row[label]
                print(f"    {'직전' if label == 'vs_prev' else 'A'} 대비 {c['delta']:+.4f} [{c['ci'][0]:+.4f}, "
                      f"{c['ci'][1]:+.4f}] 새로 맞힘 {c['gained']} / 새로 틀림 {c['lost']} -> {c['decision']}", flush=True)
        rows.append(row)
        pipeline.CACHE.mkdir(exist_ok=True)
        CACHE_PATH.write_text(json.dumps(cache), encoding="utf-8")
        (EVAL / "runs" / "tree_dev.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
    for key in ("stratum", "type"):
        print(f"\n{key}별 MRR@5 (A -> G)")
        for value in sorted({str(i[key]) for i in items}):
            ids = [i["id"] for i in items if str(i[key]) == value]
            a, g = (sum(tune.rr(r["ranks"][k]) for k in ids) / len(ids) for r in (rows[0], rows[-1]))
            print(f"  {value} ({len(ids)}문항): {a:.3f} -> {g:.3f}")


if __name__ == "__main__":
    main()
