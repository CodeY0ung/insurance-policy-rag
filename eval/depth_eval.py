"""Run 13: 기준 구성(G + KURE-nano)에서 검색 방식별 후보 수 depth만 20 -> 40, 60으로 바꿔 비교한다.

  set RAG_DEVICE=cuda & set RAG_EMBED_DEVICE=cuda & .venv-gpu\\Scripts\\python.exe -I -X utf8 eval\\depth_eval.py
depth 20은 Run 12 결과(eval/runs/rerank_kure.json)와 문항별 순위까지 같아야 한다. 다르면 멈춘다.
10문항마다 진행 상황을 출력하고 KURE 점수 캐시를 저장한다. 결과는 eval/runs/depth_kure.json.
이미 끝난 (depth, 평가셋)은 결과 파일에서 읽어 건너뛴다 (중단 후 이어서 실행).
대회 질문, 최종 확인용, v3 확인용은 읽지 않는다.
"""
import hashlib
import json
import sys
import time
from pathlib import Path

EVAL = Path(__file__).resolve().parent
ROOT = EVAL.parent
sys.path.insert(0, str(EVAL))
sys.path.insert(0, str(ROOT / "contest"))
import rerank_eval  # noqa: E402
import tree_eval  # noqa: E402
import rag  # noqa: E402
import scorer  # noqa: E402
import tree_pipeline  # noqa: E402

DEPTHS = (20, 40, 60)
SETS = [("dev", EVAL / "v2" / "dev.json"), ("image_tune", EVAL / "v3" / "image_tune.json"),
        ("v4", EVAL / "v4" / "set.json")]
OUT = EVAL / "runs" / "depth_kure.json"
REFERENCE = EVAL / "runs" / "rerank_kure.json"  # Run 12의 G + KURE (depth 20)


def run(label, system, items, cache):
    ranks, pool_units, pool_windows, start = {}, 0, 0, time.perf_counter()
    for number, item in enumerate(items, 1):
        ids = system.pool(item["question"])
        pool_units += len(ids)
        pool_windows += len({hashlib.sha1(w["scored"].encode("utf-8")).hexdigest()
                             for i in ids for w in system.chunks[i]["windows"]})
        ranks[item["id"]] = scorer.first_hit_rank(item, system.search(item["question"], 5, cache))
        if number % 10 == 0 or number == len(items):
            rerank_eval.KURE_CACHE.write_text(json.dumps(cache), encoding="utf-8")
            spent = time.perf_counter() - start
            print(f"  [{label}] {number}/{len(items)} | 경과 {spent / 60:.1f}분, 남은 예상 "
                  f"{spent / number * (len(items) - number) / 60:.1f}분", flush=True)
    seconds = time.perf_counter() - start
    summary = scorer.summarize(ranks.values())
    summary.update(ranks=ranks, seconds=seconds, seconds_per_question=seconds / len(items),
                   pool_units=pool_units / len(items), reranked_texts=pool_windows / len(items))
    return summary


def main():
    from sentence_transformers import CrossEncoder
    kure = CrossEncoder(rerank_eval.KURE[0], revision=rerank_eval.KURE[1], device=rag.DEVICE, max_length=512,
                        local_files_only=True)
    rag.reranker = lambda: kure
    options = {key: True for key in tree_pipeline.OPTIONS}
    reference = json.loads(REFERENCE.read_text(encoding="utf-8"))
    data = {name: json.loads(path.read_text(encoding="utf-8")) for name, path in SETS}
    result = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    cache = rerank_eval.read(rerank_eval.KURE_CACHE)
    for depth in DEPTHS:
        system = tree_pipeline.TreePipeline(depth=depth, **options)
        for name, _ in SETS:
            items, key = data[name], str(depth)
            row = result.setdefault(name, {}).get(key)
            if row is None:
                print(f"== depth {depth} / {name} {len(items)}문항", flush=True)
                row = run(f"{name} d{depth}", system, items, cache)
                row.update(tree_eval.diagnose(system, items, row["ranks"], True))
                if depth != DEPTHS[0]:
                    row["vs_20"] = tree_eval.compare(items, row, result[name][str(DEPTHS[0])])
                result[name][key] = row
                OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
            print(f"{name} depth {depth}: MRR@5 {row['mrr@5']:.4f}  Hit@1 {row['hit@1']:.4f}  Hit@5 {row['hit@5']:.4f}"
                  f" | 후보 안 {row['in_pool']}/{len(items)} 상한 {row['ceiling']} 실패 {row['failures']}"
                  f" | 후보 단위 {row['pool_units']:.1f}, 리랭킹 글 {row['reranked_texts']:.1f}"
                  f" | {row['seconds_per_question']:.2f}초/문항", flush=True)
            if depth == DEPTHS[0]:
                same = row["ranks"] == reference[name]["G+KURE"]["ranks"]
                print(f"    Run 12 재현: MRR@5 {reference[name]['G+KURE']['mrr@5']:.4f}, 문항별 순위 동일 {same}",
                      flush=True)
                if not same:
                    raise SystemExit("depth 20이 Run 12와 다르다. 측정을 멈춘다.")
            else:
                c = row["vs_20"]
                print(f"    20 대비 {c['delta']:+.4f} [{c['ci'][0]:+.4f}, {c['ci'][1]:+.4f}] 새로 맞힘 {c['gained']} / "
                      f"새로 틀림 {c['lost']} -> {c['decision']}", flush=True)
    rerank_eval.KURE_CACHE.write_text(json.dumps(cache), encoding="utf-8")

    # 채택 기준 (run_log Run 13, 측정 전 기록): 개발용·v4 중 하나 이상에서 구간 하한 > 0,
    # 세 평가셋 어디서도 구간 상한 < 0이 아님. 둘 다 충족하는 depth 중 작은 값. 없으면 20 유지.
    chosen = None
    for depth in DEPTHS[1:]:
        rows = {name: result[name][str(depth)]["vs_20"] for name, _ in SETS}
        better = any(rows[name]["ci"][0] > 0 for name in ("dev", "v4"))
        safe = all(rows[name]["ci"][1] >= 0 for name in rows)
        print(f"depth {depth}: 개발용·v4 중 하한 > 0 {better}, 세 평가셋 상한 >= 0 {safe}", flush=True)
        if better and safe and chosen is None:
            chosen = depth
    result["selected"] = chosen or DEPTHS[0]
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"기준이 고르는 depth: {chosen if chosen else '20 유지'}", flush=True)


if __name__ == "__main__":
    main()
