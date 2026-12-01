"""현재 최고 구성(G + KURE + depth 40 + arctic-ko 추가)에서 1위를 놓친 문항의 원인을 나눈다.

  HF_HUB_OFFLINE=1 RAG_DEVICE=cuda RAG_EMBED_DEVICE=cuda .venv-gpu\\Scripts\\python.exe -I -X utf8 eval\\rank_analysis.py
1위로 나온 글을 정답과 비교해 분류한다 (위에서부터 처음 맞는 것 하나):
  같은 글, 다른 계약: 1위 글이 정답 근거를 70% 이상 담았지만 정답이 아닌 계약(특약 지정 문항)
  경계에 걸림: 1위 글이 정답 근거를 50~70% 담음 (같은 내용인데 창이 정답 일부만 담음)
  안내자료 요약: 1위 글이 안내자료(32쪽 전)이고 정답은 본문
  같은 조, 다른 부분: 1위 글이 정답과 같은 쪽·같은 계약
  다른 조항: 그 밖
대회 질문과 확인용 문항은 읽지 않는다.
"""
import json
import sys
from collections import Counter
from pathlib import Path

EVAL = Path(__file__).resolve().parent
sys.path.insert(0, str(EVAL))
sys.path.insert(0, str(EVAL.parent / "contest"))
import rag  # noqa: E402
import rerank_eval  # noqa: E402
import scorer  # noqa: E402
import tree_pipeline  # noqa: E402

SETS = [("dev", EVAL / "v2" / "dev.json"), ("image_tune", EVAL / "v3" / "image_tune.json"), ("v4", EVAL / "v4" / "set.json")]


def best_coverage(item, text):
    return max(scorer.coverage(e["text"], text[:500]) for e in item["evidences"])


def classify(item, top):
    gold_riders = {e["rider"] for e in item["evidences"]}
    gold_pages = {e["page"] for e in item["evidences"]}
    cover = best_coverage(item, top["text"])
    if cover >= 0.7 and item.get("rider_specified") and top["rider"] not in gold_riders:
        return "같은 글, 다른 계약", cover
    if 0.5 <= cover < 0.7:
        return "경계에 걸림", cover
    if top["page"] < 32 and min(gold_pages) >= 32:
        return "안내자료 요약", cover
    if top["page"] in gold_pages and top["rider"] in gold_riders:
        return "같은 조, 다른 부분", cover
    return "다른 조항", cover


def main():
    from sentence_transformers import CrossEncoder
    kure = CrossEncoder(rerank_eval.KURE[0], revision=rerank_eval.KURE[1], device=rag.DEVICE, max_length=512,
                        local_files_only=True)
    rag.reranker = lambda: kure
    cache = rerank_eval.read(rerank_eval.KURE_CACHE)
    system = tree_pipeline.TreePipeline(depth=40, dense="both", **{k: True for k in tree_pipeline.OPTIONS})
    report, rows = {}, []
    for name, path in SETS:
        items = json.loads(path.read_text(encoding="utf-8"))
        summary = rerank_eval.run(name, system, items, cache, rerank_eval.KURE_CACHE)
        counts = Counter()
        for number, item in enumerate(items, 1):
            rank = summary["ranks"][item["id"]]
            if rank == 1:
                continue
            found = system.search(item["question"], 5, cache)
            kind, cover = classify(item, found[0])
            counts[(("5위 밖" if rank is None else "2~5위"), kind)] += 1
            rows.append({"set": name, "id": item["id"], "rank": rank, "kind": kind, "top_cover": round(cover, 2),
                         "two_part": item.get("two_part"), "rider_specified": item.get("rider_specified"),
                         "question": item["question"], "gold_page": item["evidences"][0]["page"],
                         "gold_rider": item["evidences"][0]["rider"], "top_page": found[0]["page"],
                         "top_rider": found[0]["rider"], "top_text": " ".join(found[0]["text"].split())[:160],
                         "gold_text": " ".join(item["evidences"][0]["text"].split())[:160]})
        report[name] = {"mrr@5": summary["mrr@5"], "hit@1": summary["hit@1"], "hit@5": summary["hit@5"],
                        "counts": {f"{a} / {b}": n for (a, b), n in sorted(counts.items())}}
        print(f"{name}: MRR@5 {summary['mrr@5']:.4f} Hit@1 {summary['hit@1']:.4f} Hit@5 {summary['hit@5']:.4f}", flush=True)
        for key, n in sorted(counts.items()):
            print(f"  {key[0]} / {key[1]}: {n}", flush=True)
    total = Counter(r["kind"] for r in rows)
    print("전체 1위 놓침", len(rows), dict(total.most_common()))
    print("두 가지 질문", sum(bool(r["two_part"]) for r in rows), "| 특약 지정", sum(bool(r["rider_specified"]) for r in rows))
    (EVAL / "runs" / "rank_analysis.json").write_text(json.dumps({"summary": report, "rows": rows}, ensure_ascii=False,
                                                                indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
