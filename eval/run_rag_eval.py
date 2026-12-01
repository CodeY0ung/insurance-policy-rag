"""전체 RAG 시험: (1) 개발용 문항으로 검색 단계별 점수 (2) 테스트 질문 10개로 답변·인용·보류.

실행:  .venv\\Scripts\\python.exe -I -X utf8 eval\\run_rag_eval.py <retrieval|answers>
대회 질문과 최종 확인용 문항은 읽지 않는다.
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
import answer as answering  # noqa: E402
import rag  # noqa: E402
import scorer  # noqa: E402

STAGES = ["vector", "bm25", "hybrid", "rerank"]
LABELS = {"vector": "벡터만 (Run 1)", "bm25": "BM25만 (참고)", "hybrid": "하이브리드 (Run 5)", "rerank": "하이브리드+리랭킹 (Run 6)"}


def interval(values, seed=1, rounds=20000):
    rng = random.Random(seed)
    sample = sorted(sum(rng.choice(values) for _ in values) / len(values) for _ in range(rounds))
    return sample[int(rounds * 0.025)], sample[int(rounds * 0.975)]


def retrieval():
    items = json.loads((EVAL / "v2" / "dev.json").read_text(encoding="utf-8"))
    rag.retrieve("준비")  # 모델과 색인을 미리 읽어 시간에서 뺀다
    ranks = {s: {} for s in STAGES}
    seconds = {s: [] for s in STAGES}
    candidate_hit, top_scores, below = 0, {}, []
    for item in items:
        q, clock = item["question"], time.perf_counter
        t0 = clock()
        vector = rag.vector_search(q, rag.CANDIDATES)
        t1 = clock()
        keyword = rag.bm25_search(q, rag.CANDIDATES)
        t2 = clock()
        pool = rag.fuse([vector, keyword], rag.CANDIDATES)
        t3 = clock()
        final = rag.rerank(q, pool, 5)
        t4 = clock()
        for stage, results, spent in (("vector", vector[:5], t1 - t0), ("bm25", keyword[:5], t2 - t1),
                                      ("hybrid", pool[:5], t3 - t0), ("rerank", final, t4 - t0)):
            ranks[stage][item["id"]] = scorer.first_hit_rank(item, results)
            seconds[stage].append(spent)
        candidate_hit += any(scorer.first_hit_rank(item, [c]) for c in pool)
        top_scores[item["id"]] = final[0]["score"]
        if final[0]["score"] < answering.THRESHOLD:
            below.append(item["id"])
    score = lambda r: 1 / r if r else 0
    report = {"n": len(items), "stages": {}, "candidate20_hit": candidate_hit / len(items),
              "abstain_by_threshold_in_policy": below, "top_score_median": sorted(top_scores.values())[len(items) // 2]}
    for stage in STAGES:
        row = scorer.summarize(ranks[stage].values())
        row["ms"] = sorted(seconds[stage])[len(items) // 2] * 1000
        for name, keep in (("특약 지정", lambda i: i["rider_specified"]), ("특약 미지정", lambda i: not i["rider_specified"]),
                           ("격식", lambda i: i["style"] == "formal"), ("일상", lambda i: i["style"] == "casual")):
            row[name] = scorer.summarize(ranks[stage][i["id"]] for i in items if keep(i))["mrr@5"]
        row["ranks"] = ranks[stage]
        report["stages"][stage] = row
        print(f"{LABELS[stage]:<22} MRR@5 {row['mrr@5']:.4f}  Hit@1 {row['hit@1']:.4f}  Hit@5 {row['hit@5']:.4f}  "
              f"{row['ms']:.0f}ms | 특약 지정 {row['특약 지정']:.3f} 미지정 {row['특약 미지정']:.3f} | 격식 {row['격식']:.3f} 일상 {row['일상']:.3f}")
    for new, old in (("hybrid", "vector"), ("rerank", "hybrid"), ("rerank", "vector")):
        diff = [score(ranks[new][i["id"]]) - score(ranks[old][i["id"]]) for i in items]
        low, high = interval(diff)
        gained = sum(not ranks[old][k] and bool(ranks[new][k]) for k in ranks[new])
        lost = sum(bool(ranks[old][k]) and not ranks[new][k] for k in ranks[new])
        report[f"{new}_vs_{old}"] = [sum(diff) / len(diff), low, high, gained, lost]
        print(f"{new} - {old}: {sum(diff) / len(diff):+.4f} [{low:+.4f}, {high:+.4f}]  새로 맞힘 {gained} / 새로 틀림 {lost}")
    missed = [i["id"] for i in items if not ranks["rerank"][i["id"]]]
    print(f"결합 후보 20개 안에 정답: {candidate_hit / len(items):.1%} | 최종 Top-5 실패 {len(missed)}개")
    print(f"리랭커 1위 점수 중앙값 {report['top_score_median']:.2f} | 임계값 {answering.THRESHOLD} 때문에 "
          f"약관 안 질문을 보류하게 되는 수 {len(below)}/{len(items)}")
    (EVAL / "runs" / "run005_006_rag.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")


def answers():
    questions = json.loads((ROOT / "lab" / "test_questions.json").read_text(encoding="utf-8"))
    rows, cost = [], 0.0
    for q in questions:
        start = time.perf_counter()
        result = answering.answer(q["question"])
        cost += result["cost_usd"]
        top = result["retrieved"][0]["score"]
        rows.append({**q, **result, "seconds": time.perf_counter() - start,
                     "retrieved": [{k: c[k] for k in ("chunk_id", "page", "clause", "score", "text")}
                                   for c in result["retrieved"]]})
        good = sum(c["quote_ok"] for c in result["citations"])
        print(f"\n{q['id']} [{'약관 안' if q['in_policy'] else '약관 밖'}] {q['question']}")
        print(f"  1위 점수 {top:.2f} | 근거로 쓴 청크 {len(result['used'])} | 보류 {result['abstained_by'] or '아니오'} | "
              f"인용 {good}/{len(result['citations'])} 원문 일치 | {rows[-1]['seconds']:.0f}초")
        print("  답:", " ".join(result["answer"].split()))
        for c in result["citations"]:
            print(f"    [{c['number']}] p.{c['page']} {c['clause'][:30] if c['clause'] else ''} {'일치' if c['quote_ok'] else '불일치'}")
    print(f"\n호출 비용(정가 기준) {cost:.3f} 달러")
    (EVAL / "runs" / "run007_answers.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    {"retrieval": retrieval, "answers": answers}[sys.argv[1]]()
