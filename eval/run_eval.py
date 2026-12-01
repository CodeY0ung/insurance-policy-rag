"""검수를 통과한 자체 평가 문항으로 contest/baseline.py의 검색을 채점하고, 실패를 단계별로 나눈다.

실행:  .venv\\Scripts\\python.exe -I -X utf8 eval\\run_eval.py run001
인자: <run 이름> [baseline|clean] [human|customer|dev|final]. human = 사용자 검수 문항, customer = 고객 말투 문항(모델 검수).
두 묶음의 점수는 섞지 않는다. 대회 질문은 읽지 않는다. 결과는 eval/runs/<이름>.json (문항 id, 순위, 청크 id만 저장).
"""
import json
import sys
import time
from collections import Counter
from pathlib import Path

import numpy as np

EVAL = Path(__file__).resolve().parent
sys.path.insert(0, str(EVAL))
sys.path.insert(0, str(EVAL.parent / "contest"))
import baseline  # noqa: E402
import scorer  # noqa: E402

CANDIDATES = 50  # 정답 청크가 이 순위 안에 있으면 '순위' 실패, 밖이면 '1차 검색' 실패


def load_items(which="human"):
    if which == "customer":
        return json.loads((EVAL / "customer_set.json").read_text(encoding="utf-8"))
    if which in ("dev", "final"):  # 평가셋 v2 (모델 검수). final은 후보를 정한 뒤에만 측정한다
        return json.loads((EVAL / "v2" / f"{which}.json").read_text(encoding="utf-8"))
    if which != "human":
        raise ValueError(f"알 수 없는 평가 묶음: {which}")
    items = json.loads((EVAL / "review_set.json").read_text(encoding="utf-8"))
    review = json.loads((EVAL / "review_result.json").read_text(encoding="utf-8"))
    passed = {r["id"] for r in review if r["verdict"] == "pass"}
    return [item for item in items if item["id"] in passed]


def is_answer(item, chunk):
    return scorer.first_hit_rank(item, [chunk]) == 1


def main(name, variant="baseline", which="human"):
    items = load_items(which)
    data = baseline.collection(variant).get(include=["documents", "metadatas", "embeddings"])
    chunks = [{"chunk_id": i, **meta, "text": text}
              for i, meta, text in zip(data["ids"], data["metadatas"], data["documents"])]
    matrix = np.asarray(data["embeddings"], dtype=np.float32)

    # 추출 단계 확인용: 나누기 전의 쪽별 글을 다시 추출한다
    pages = dict(baseline.parse_pages(variant))

    baseline.retrieve("준비", variant=variant)  # 모델·색인을 미리 읽어 검색 시간에서 뺀다
    results, stages, rows, seconds, same_as_exact = {}, {}, [], [], 0
    for item in items:
        start = time.perf_counter()
        top = baseline.retrieve(item["question"], 5, variant)
        seconds.append(time.perf_counter() - start)
        results[item["id"]] = top

        # 전수 비교 순위 (Chroma의 근사 검색과 대조하고, 정답 청크가 몇 위인지 찾는다)
        order = np.argsort(-(matrix @ baseline.search.embed([item["question"]], "query: ")[0]), kind="stable")
        same_as_exact += [chunks[i]["chunk_id"] for i in order[:5]] == [c["chunk_id"] for c in top]
        exact_rank = next((rank for rank, i in enumerate(order, 1) if is_answer(item, chunks[i])), None)

        if scorer.first_hit_rank(item, top) is None:
            parsed = any(scorer.coverage(e["text"], pages[e["page"]] + "\n" + pages.get(e["page"] + 1, "")) >= 0.7
                         for e in item["evidences"])
            if exact_rank is None:
                stages[item["id"]] = "청킹" if parsed else "추출"
            elif exact_rank > CANDIDATES:
                stages[item["id"]] = "1차 검색"
            elif exact_rank > 5:
                stages[item["id"]] = "순위"
            else:
                stages[item["id"]] = "근사 검색 차이"
        rows.append({"id": item["id"], "answer_rank_exact": exact_rank, "top5": [c["chunk_id"] for c in top]})

    report = scorer.evaluate(items, results)
    for row in rows:
        row["rank"] = report["ranks"][row["id"]]
        row["failure_stage"] = stages.get(row["id"])

    def line(label, s):
        print(f"{label}: n={s['n']}  MRR@5={s['mrr@5']:.4f}  Hit@1={s['hit@1']:.4f}  Hit@5={s['hit@5']:.4f}")

    line("전체", report["all"])
    for key, label in (("rider_specified", "특약 지정"), ("rider_unspecified", "특약 미지정")):
        if key in report:
            line(label, report[key])
    without = [i for i in items if i["id"] != "s39"]
    if len(without) < len(items):
        line("참고(s39 제외)", scorer.evaluate(without, results)["all"])
    for label, group in (("정답 위치 1곳", [i for i in items if len(i["evidences"]) == 1]),
                         ("정답 위치 2곳 이상", [i for i in items if len(i["evidences"]) > 1])):
        if group:
            line(label, scorer.evaluate(group, results)["all"])
    print("실패 단계:", dict(Counter(stages.values())))
    print(f"Chroma 상위 5 = 전수 비교 상위 5: {same_as_exact}/{len(items)}")
    print(f"검색 시간 중앙값 {sorted(seconds)[len(seconds) // 2] * 1000:.0f}ms/질문")
    for row in rows:
        if row["failure_stage"]:
            print(f"  실패 {row['id']} [{row['failure_stage']}] 정답 청크의 전수 비교 순위: {row['answer_rank_exact']}")

    (EVAL / "runs").mkdir(exist_ok=True)
    (EVAL / "runs" / f"{name}.json").write_text(
        json.dumps({"variant": variant, "set": which, "report": {k: v for k, v in report.items() if k != "ranks"}, "chunks": len(chunks),
                    "items": rows}, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    if not 2 <= len(sys.argv) <= 4:
        raise SystemExit("사용법: run_eval.py <run 이름> [baseline|clean] [human|customer|dev|final]")
    main(*sys.argv[1:])
