"""Run 20 1단계: KURE-Reranker-base로 상위 20개 후보만 다시 채점한다 (전체 후보가 아니라서 빠르다).

  HF_HUB_OFFLINE=1 .venv-gpu\\Scripts\\python.exe -I -X utf8 eval\\local_stage1.py
점수는 contest/cache/local_scores_kurebase.json에 저장한다 (키: 질문+글 해시). 중단 후 다시 실행하면 이어서 한다.
"""
import hashlib
import json
import sys
import time
from pathlib import Path

EVAL = Path(__file__).resolve().parent
sys.path.insert(0, str(EVAL))
import local_common as lc  # noqa: E402

REPO, REVISION = "nlpai-lab/KURE-Reranker-base", "0ca23195dc2c37177e7458330e2286e2f9fa04b3"
CACHE = lc.ROOT / "contest" / "cache" / "local_scores_kurebase.json"


def main():
    import torch
    from sentence_transformers import CrossEncoder
    model = CrossEncoder(REPO, revision=REVISION, device="cuda", max_length=512, local_files_only=True,
                         model_kwargs={"dtype": torch.bfloat16})
    cands, items = lc.load()
    cache = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
    result, start = {}, time.perf_counter()
    for name in ("v4", "image_tune", "dev"):
        rows, orders_base, orders_only, orders_mix = cands[name], {}, {}, {}
        for number, row in enumerate(rows, 1):
            keys = [hashlib.sha1(f"{row['question']}\x00{lc.scored_text(c)}".encode("utf-8")).hexdigest()
                    for c in row["candidates"]]
            todo = [(k, c) for k, c in zip(keys, row["candidates"]) if k not in cache]
            if todo:
                scores = model.predict([(row["question"], lc.scored_text(c)) for _, c in todo],
                                       activation_fn=torch.nn.Identity(), show_progress_bar=False, batch_size=8)
                cache.update({k: float(s) for (k, _), s in zip(todo, scores)})
            scores = [cache[k] for k in keys]
            only = sorted(range(len(keys)), key=lambda n: (-scores[n], n))
            by_base = {n: r for r, n in enumerate(only)}
            mix = sorted(range(len(keys)), key=lambda n: (n + by_base[n], n))  # nano 순위 + base 순위의 합
            orders_base[row["id"]], orders_only[row["id"]], orders_mix[row["id"]] = list(range(len(keys))), only, mix
            if number % 20 == 0 or number == len(rows):
                CACHE.write_text(json.dumps(cache), encoding="utf-8")
                spent = time.perf_counter() - start
                print(f"  {name} {number}/{len(rows)} | 경과 {spent / 60:.1f}분", flush=True)
        base = lc.ranks_for(items[name], rows, orders_base)
        result[name] = {"nano": lc.report("KURE-nano (기준, 상위 5)", name, base, base),
                        "base만": lc.report("KURE-base만", name, base, lc.ranks_for(items[name], rows, orders_only)),
                        "순위합": lc.report("nano+base 순위 합", name, base, lc.ranks_for(items[name], rows, orders_mix))}
        (lc.EVAL / "runs" / "local_stage1.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
