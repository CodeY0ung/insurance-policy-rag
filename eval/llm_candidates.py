"""Run 17 1단계: 기준 구성(G + KURE-nano + depth 40 + arctic 교체)의 상위 10개 후보를 파일로 저장한다.

  HF_HUB_OFFLINE=1 .venv\\Scripts\\python.exe -I -X utf8 eval\\llm_candidates.py
LLM 재정렬(eval/llm_rerank.py)의 입력이다. 리랭커 점수는 저장된 캐시를 쓴다. 대회 질문과 확인용 문항은 읽지 않는다.
"""
import json
import os
import sys
from pathlib import Path

EVAL = Path(__file__).resolve().parent
sys.path.insert(0, str(EVAL))
sys.path.insert(0, str(EVAL.parent / "contest"))
import rag  # noqa: E402
import rerank_eval  # noqa: E402
import tree_pipeline  # noqa: E402

TOP = int(sys.argv[1]) if len(sys.argv) > 1 else 10  # Run 19: 20도 비교
SETS = [("v4", EVAL / "v4" / "set.json"), ("image_tune", EVAL / "v3" / "image_tune.json"), ("dev", EVAL / "v2" / "dev.json")]
if os.environ.get("CAND_SET") in ("train", "train2"):  # Run 26/27: 학습용 질문의 후보
    SETS = [(os.environ["CAND_SET"], EVAL / os.environ["CAND_SET"] / "set.json")]
TAG = os.environ.get("CAND_TAG", "")  # Run 25: 실험 후보 파일을 따로 저장
OUT = EVAL / "runs" / (f"llm_candidates{TAG}.json" if TOP == 10 else f"llm_candidates_top{TOP}{TAG}.json")


def main():
    from sentence_transformers import CrossEncoder
    kure = None

    def reranker():  # 캐시에 없는 쌍이 있을 때만 불러온다
        nonlocal kure
        if kure is None:
            print("캐시에 없는 쌍이 있어 KURE-nano를 불러옵니다", flush=True)
            kure = CrossEncoder(rerank_eval.KURE[0], revision=rerank_eval.KURE[1], device=rag.DEVICE, max_length=512,
                                local_files_only=True)
        return kure

    rag.reranker = reranker
    cache = rerank_eval.read(rerank_eval.KURE_CACHE)
    system = tree_pipeline.TreePipeline(depth=40, dense="arctic", **{k: True for k in tree_pipeline.OPTIONS})
    result = {}
    for name, path in SETS:
        items = json.loads(path.read_text(encoding="utf-8"))
        rows = []
        for number, item in enumerate(items, 1):
            found = system.search(item["question"], TOP, cache)
            rows.append({"id": item["id"], "question": item["question"],
                         "candidates": [{"text": w["text"], "rider": w["rider"], "page": w["page"],
                                         "header": w["scored"].split("\n", 1)[0], "shown": w.get("shown", w["text"])} for w in found]})
            if number % 50 == 0 or number == len(items):
                print(f"{name} {number}/{len(items)}", flush=True)
        result[name] = rows
        OUT.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    if kure is not None:
        rerank_eval.KURE_CACHE.write_text(json.dumps(cache), encoding="utf-8")


if __name__ == "__main__":
    main()
