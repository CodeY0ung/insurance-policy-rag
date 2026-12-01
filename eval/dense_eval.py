"""Run 14 2단계: G + KURE + depth 40에서 벡터 검색 모델만 바꿔 비교한다.

  HF_HUB_OFFLINE=1 RAG_DEVICE=cuda RAG_EMBED_DEVICE=cuda .venv-gpu\\Scripts\\python.exe -I -X utf8 eval\\dense_eval.py
구성: e5 (현재, 기준) / arctic (교체) / both (두 벡터 검색 + BM25). 대회 질문과 확인용 문항은 읽지 않는다.
"""
import json
import sys
from pathlib import Path

EVAL = Path(__file__).resolve().parent
sys.path.insert(0, str(EVAL))
sys.path.insert(0, str(EVAL.parent / "contest"))
import rag  # noqa: E402
import rerank_eval  # noqa: E402
import tree_eval  # noqa: E402
import tree_pipeline  # noqa: E402

DEPTH = 40
SETS = [("dev", EVAL / "v2" / "dev.json"), ("image_tune", EVAL / "v3" / "image_tune.json"), ("v4", EVAL / "v4" / "set.json")]
OUT = EVAL / "runs" / "dense_kure.json"


def main():
    from sentence_transformers import CrossEncoder
    kure = CrossEncoder(rerank_eval.KURE[0], revision=rerank_eval.KURE[1], device=rag.DEVICE, max_length=512,
                        local_files_only=True)
    rag.reranker = lambda: kure
    cache = rerank_eval.read(rerank_eval.KURE_CACHE)
    options = {key: True for key in tree_pipeline.OPTIONS}
    result = json.loads(OUT.read_text(encoding="utf-8")) if OUT.exists() else {}
    for dense in ("e5", "arctic", "both"):
        system = tree_pipeline.TreePipeline(depth=DEPTH, dense=dense, **options)
        for name, path in SETS:
            if dense in result.get(name, {}):
                continue
            items = json.loads(path.read_text(encoding="utf-8"))
            summary = rerank_eval.run(f"{name} {dense}", system, items, cache, rerank_eval.KURE_CACHE)
            summary.update(tree_eval.diagnose(system, items, summary["ranks"], True))
            summary.pop("impossible", None)
            base = result.get(name, {}).get("e5")
            if base:
                summary["vs_e5"] = tree_eval.compare(items, summary, base)
            result.setdefault(name, {})[dense] = summary
            c = summary.get("vs_e5", {})
            print(f"{name} {dense}: MRR@5 {summary['mrr@5']:.4f} Hit@1 {summary['hit@1']:.4f} Hit@5 {summary['hit@5']:.4f} "
                  f"| 후보 안 {summary['in_pool']} 실패 {summary['failures']}"
                  + (f" | e5 대비 {c['delta']:+.4f} [{c['ci'][0]:+.4f}, {c['ci'][1]:+.4f}] 새로 맞힘 {c['gained']} / "
                     f"새로 틀림 {c['lost']} -> {c['decision']}" if c else ""), flush=True)
            OUT.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    for dense in ("e5", "arctic", "both"):
        blend = 0.7 * result["dev"][dense]["mrr@5"] + 0.3 * result["v4"][dense]["mrr@5"]
        print(f"혼합값(개발용 0.7 + v4 0.3) {dense}: {blend:.4f}")


if __name__ == "__main__":
    main()
