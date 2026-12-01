"""Run 12: 문서 트리 G에서 리랭커 모델만 바꿔 비교한다. 순서: v3 조정용 -> v4(있으면) -> 개발용.

  .venv\\Scripts\\python.exe -I -X utf8 eval\\rerank_eval.py
v4가 있으면 수업 Baseline과 튜닝 A도 재서 리더보드 점수와 비교한다 (Run 11 합격 기준).
10문항마다 진행 상황과 남은 시간을 출력하고 점수 캐시를 저장한다. 중단 후 다시 실행하면 이어서 한다.
대회 질문, 최종 확인용, v3 확인용은 읽지 않는다.
"""
import json
import sys
import time
from pathlib import Path

EVAL = Path(__file__).resolve().parent
ROOT = EVAL.parent
sys.path.insert(0, str(EVAL))
sys.path.insert(0, str(ROOT / "contest"))
import tune  # noqa: E402
import tree_eval  # noqa: E402
import pipeline  # noqa: E402
import rag  # noqa: E402
import scorer  # noqa: E402
import tree_pipeline  # noqa: E402

KURE = ("nlpai-lab/KURE-Reranker-nano", "ad02a90a6bb00811bc9bfe9fdf2f0fdb7f89ad64")
KURE_CACHE = pipeline.CACHE / "rerank_scores_kure.json"
SETS = [("image_tune", EVAL / "v3" / "image_tune.json"), ("v4", EVAL / "v4" / "set.json"),
        ("dev", EVAL / "v2" / "dev.json")]
LEADERBOARD = {"Baseline": (0.5321, 0.6800), "A": (0.7707, 0.8560), "G": (0.8295, 0.9280)}


def read(path):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def run(label, system, items, cache, path):
    ranks, start = {}, time.perf_counter()
    for number, item in enumerate(items, 1):
        found = system.search(item["question"], 5, cache)
        ranks[item["id"]] = scorer.first_hit_rank(item, found)
        if number % 10 == 0 or number == len(items):
            path.write_text(json.dumps(cache), encoding="utf-8")
            spent = time.perf_counter() - start
            print(f"  [{label}] {number}/{len(items)} | 경과 {spent / 60:.1f}분, 남은 예상 "
                  f"{spent / number * (len(items) - number) / 60:.1f}분", flush=True)
    summary = scorer.summarize(ranks.values())
    summary.update(ranks=ranks, seconds=time.perf_counter() - start)
    return summary


def show(label, s):
    print(f"{label}: MRR@5 {s['mrr@5']:.4f}  Hit@1 {s['hit@1']:.4f}  Hit@5 {s['hit@5']:.4f}", flush=True)


def difference(items, new, old, label):
    c = tree_eval.compare(items, new, old)
    print(f"    {label} {c['delta']:+.4f} [{c['ci'][0]:+.4f}, {c['ci'][1]:+.4f}] 새로 맞힘 {c['gained']} / "
          f"새로 틀림 {c['lost']} -> {c['decision']}", flush=True)
    return c


def main():
    import torch
    from sentence_transformers import CrossEncoder
    kure = CrossEncoder(KURE[0], revision=KURE[1], device=rag.DEVICE, max_length=512, local_files_only=True)
    original = rag.reranker
    options = {key: True for key in tree_pipeline.OPTIONS}
    selected = json.loads((EVAL / "runs" / "tuning.json").read_text(encoding="utf-8"))["selected"]
    result = {}
    for name, path in SETS:
        if not path.exists():
            print(f"== {name}: 파일이 없어 건너뜀", flush=True)
            continue
        items = json.loads(path.read_text(encoding="utf-8"))
        print(f"== {name} {len(items)}문항", flush=True)
        rows = {}
        rag.reranker = original
        old_cache = read(tree_eval.CACHE_PATH)
        if name == "v4":
            for label, config in (("Baseline", {}), ("A", selected)):
                rows[label] = run(label, pipeline.Pipeline(**config), items, old_cache, tree_eval.CACHE_PATH)
                show(label, rows[label])
        system = tree_pipeline.TreePipeline(**options)
        rows["G"] = run("G mmarco", system, items, old_cache, tree_eval.CACHE_PATH)
        show("G (mmarco)", rows["G"])
        if name == "v4":
            difference(items, rows["G"], rows["A"], "G - A")
            for label, (mrr, hit) in LEADERBOARD.items():
                s = rows[label]
                print(f"    리더보드 대비 {label}: MRR {s['mrr@5'] - mrr:+.4f}, Hit@5 {s['hit@5'] - hit:+.4f}")
        rag.reranker = lambda: kure
        rows["G+KURE"] = run("G KURE", system, items, read(KURE_CACHE), KURE_CACHE)
        show("G + KURE-nano", rows["G+KURE"])
        rows["G+KURE"]["vs_G"] = difference(items, rows["G+KURE"], rows["G"], "KURE - mmarco")
        for key in ("style", "layer", "rider_specified"):
            for value in sorted({str(i[key]) for i in items if key in i}):
                ids = [i["id"] for i in items if str(i.get(key)) == value]
                a, b = (sum(tune.rr(rows[r]["ranks"][q]) for q in ids) / len(ids) for r in ("G", "G+KURE"))
                print(f"    {key}={value} ({len(ids)}): {a:.3f} -> {b:.3f}")
        result[name] = rows
        (EVAL / "runs" / "rerank_kure.json").write_text(json.dumps(result, ensure_ascii=False, indent=1),
                                                        encoding="utf-8")


if __name__ == "__main__":
    main()
