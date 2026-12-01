"""개발용 문항으로 설정을 하나씩 바꿔 비교한다. 판정: 직전 채택 구성 대비 문항별 RR 차이의 95% 구간이 0보다 위면 채택.

  .venv\\Scripts\\python.exe -I -X utf8 eval\\tune.py failures       # 현재 채택 후보(하이브리드+리랭킹)의 실패 분석
  .venv\\Scripts\\python.exe -I -X utf8 eval\\tune.py run            # EXPERIMENTS를 순서대로 (채택되면 다음 실험의 기준이 바뀜)
  .venv\\Scripts\\python.exe -I -X utf8 eval\\tune.py final          # 튜닝이 끝난 뒤 한 번만: 최종 확인용 120문항
대회 질문은 읽지 않는다.
"""
import json
import random
import sys
import time
from pathlib import Path

EVAL = Path(__file__).resolve().parent
ROOT = EVAL.parent
sys.path.insert(0, str(EVAL))
sys.path.insert(0, str(ROOT / "contest"))
import pipeline  # noqa: E402
import scorer  # noqa: E402

START = {"mode": "hybrid", "rerank": True}  # 실습 4~5까지 적용해 이미 채택한 구성 (Run 6)
EXPERIMENTS = [  # 실행 전에 docs/run_log.md에 적은 순서
    ("E1 특약 이름이 있으면 그 특약만", {"rider_filter": True}),
    ("E2 색인 글에 계약 이름 붙이기", {"context": True}),
    ("E3 리랭킹 후보 20->40", {"pool": 40}),
    ("E4 제목에서 먼저 분할", {"structure": True}),
    ("E5 짧은 조각 합치기", {"merge_short": True}),
    ("E6 정제 추가", {"clean": True}),
    ("E7 겹침 100->200", {"overlap": 200}),
]
CACHE_PATH = pipeline.CACHE / "rerank_scores.json"


def load(name):
    return json.loads((EVAL / "v2" / f"{name}.json").read_text(encoding="utf-8"))


def rr(rank):
    return 1 / rank if rank else 0.0


def interval(values, seed=1, rounds=20000):
    rng = random.Random(seed)
    sample = sorted(sum(rng.choice(values) for _ in values) / len(values) for _ in range(rounds))
    return sample[int(rounds * 0.025)], sample[int(rounds * 0.975)]


def evaluate(config, items, cache):
    system = pipeline.Pipeline(**config)
    ranks, results, start = {}, {}, time.perf_counter()
    for item in items:
        found = system.search(item["question"], 5, cache)
        results[item["id"]] = found
        ranks[item["id"]] = scorer.first_hit_rank(item, found)
    summary = scorer.summarize(ranks.values())
    for name, keep in (("rider_specified", True), ("rider_unspecified", False)):
        group = [ranks[i["id"]] for i in items if i["rider_specified"] is keep]
        summary[name] = scorer.summarize(group)["mrr@5"]
    summary.update(ranks=ranks, chunks=len(system.chunks), seconds=time.perf_counter() - start,
                   short=sum(len(c["text"]) < 150 for r in results.values() for c in r))
    return system, summary, results


def read_cache():
    return json.loads(CACHE_PATH.read_text(encoding="utf-8")) if CACHE_PATH.exists() else {}


def save_cache(cache):
    pipeline.CACHE.mkdir(exist_ok=True)
    CACHE_PATH.write_text(json.dumps(cache), encoding="utf-8")


def line(label, s):
    return (f"{label}: MRR@5 {s['mrr@5']:.4f}  Hit@1 {s['hit@1']:.4f}  Hit@5 {s['hit@5']:.4f} | 특약 지정 "
            f"{s['rider_specified']:.3f} 미지정 {s['rider_unspecified']:.3f} | 청크 {s['chunks']}")


def failures():
    items, cache = load("dev"), read_cache()
    system, summary, results = evaluate(START, items, cache)
    save_cache(cache)
    print(line("시작 구성", summary))
    counts = {}
    for item in items:
        if summary["ranks"][item["id"]]:
            continue
        pool = system.candidates(item["question"], 20)
        in_pool = any(scorer.first_hit_rank(item, [system.chunks[i]]) for i in pool)
        exists = any(scorer.first_hit_rank(item, [c]) for c in system.chunks)
        other_rider = bool(scorer.first_hit_rank(item, [{"text": c["text"]} for c in results[item["id"]]]))
        top_riders = {c["rider"] for c in results[item["id"]]}
        wanted = {e["rider"] for e in item["evidences"]}
        stage = "청킹(담은 청크 없음)" if not exists else "리랭킹에서 밀림" if in_pool else "후보 20개에 없음"
        key = (stage, "특약 지정" if item["rider_specified"] else "특약 미지정")
        counts.setdefault(key, {"n": 0, "같은 글이 다른 특약으로 검색됨": 0, "Top-5에 정답 특약이 없음": 0})
        counts[key]["n"] += 1
        counts[key]["같은 글이 다른 특약으로 검색됨"] += item["rider_specified"] and other_rider
        counts[key]["Top-5에 정답 특약이 없음"] += not (top_riders & wanted)
    total = sum(v["n"] for v in counts.values())
    print(f"실패 {total}개")
    for key, value in sorted(counts.items()):
        print(" ", key, value)
    specified = [i for i in items if i["rider_specified"]]
    named = sum(bool(system.named_riders(i["question"])) for i in specified)
    print(f"특약 지정 문항 {len(specified)}개 중 질문에서 특약 이름을 찾은 것 {named}개 / 미지정 문항에서 잘못 찾은 것 "
          f"{sum(bool(system.named_riders(i['question'])) for i in items if not i['rider_specified'])}개")


def run():
    items, cache = load("dev"), read_cache()
    _, current, _ = evaluate(START, items, cache)
    config, history = dict(START), [{"name": "S0 시작(하이브리드+리랭킹)", "config": dict(START), **current, "decision": "기준"}]
    print(line("S0", current), flush=True)
    for name, change in EXPERIMENTS:
        trial = {**config, **change}
        _, summary, _ = evaluate(trial, items, cache)
        diff = [rr(summary["ranks"][i["id"]]) - rr(current["ranks"][i["id"]]) for i in items]
        low, high = interval(diff)
        mean = sum(diff) / len(diff)
        decision = "채택" if low > 0 else "기각" if high < 0 else "판단 불가"
        gained = sum(not current["ranks"][k] and bool(summary["ranks"][k]) for k in current["ranks"])
        lost = sum(bool(current["ranks"][k]) and not summary["ranks"][k] for k in current["ranks"])
        history.append({"name": name, "config": trial, **summary, "delta": mean, "ci": [low, high],
                        "gained": gained, "lost": lost, "decision": decision})
        print(line(name, summary))
        print(f"    차이 {mean:+.4f} [{low:+.4f}, {high:+.4f}] 새로 맞힘 {gained} / 새로 틀림 {lost} -> {decision} "
              f"({summary['seconds']:.0f}초)", flush=True)
        if decision == "채택":
            config, current = trial, summary
        save_cache(cache)
        (EVAL / "runs" / "tuning.json").write_text(
            json.dumps({"history": history, "selected": config}, ensure_ascii=False, indent=1), encoding="utf-8")
    print("채택 구성:", config)


def final():
    items, cache = load("final"), read_cache()
    selected = json.loads((EVAL / "runs" / "tuning.json").read_text(encoding="utf-8"))["selected"]
    rows = {}
    for name, config in (("수업 Baseline(벡터)", {}), ("하이브리드+리랭킹", START), ("튜닝 채택 구성", selected)):
        _, summary, _ = evaluate(config, items, cache)
        rows[name] = {"config": config, **summary}
        print(line(name, summary), flush=True)
    names = list(rows)
    for new, old in ((names[2], names[0]), (names[2], names[1])):
        diff = [rr(rows[new]["ranks"][i["id"]]) - rr(rows[old]["ranks"][i["id"]]) for i in items]
        low, high = interval(diff)
        rows[new][f"vs {old}"] = [sum(diff) / len(diff), low, high]
        print(f"{new} - {old}: {sum(diff) / len(diff):+.4f} [{low:+.4f}, {high:+.4f}]")
    save_cache(cache)
    (EVAL / "runs" / "tuning_final.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    {"failures": failures, "run": run, "final": final}[sys.argv[1]]()
