"""Run 37: 후보 앞 K개만 Qwen QLoRA로 재정렬했을 때 점수. 저장된 점수만 쓴다(모델·API 없음).
실행: .venv-gpu\Scripts\python.exe -I -X utf8 eval\topk_rerank.py
"""
import hashlib
import json
import sys
from pathlib import Path

EVAL = Path(__file__).resolve().parent
sys.path.insert(0, str(EVAL))
import local_common as lc  # noqa: E402

CACHE = json.loads((lc.ROOT / "contest" / "cache" / "qlora_scores.json").read_text(encoding="utf-8"))
KS = (5, 10, 15, 20)


def main():
    cands, items = lc.load()
    out = {}
    for name in ("v4", "image_tune", "dev"):
        rows = cands[name]
        orders = {k: {} for k in KS}
        missing = 0
        for row in rows:
            keys = [hashlib.sha1(f"{row['question']}\x00{lc.scored_text(c)}".encode("utf-8")).hexdigest() for c in row["candidates"]]
            scores = [CACHE.get(k) for k in keys]
            missing += sum(s is None for s in scores)
            for k in KS:
                head = [n for n in range(min(k, len(keys))) if scores[n] is not None]
                orders[k][row["id"]] = sorted(head, key=lambda n: (-scores[n], n))
        ranks = {k: lc.ranks_for(items[name], rows, orders[k]) for k in KS}
        print(f"[{name}] 질문 {len(rows)}개, 점수 없는 후보 {missing}개", flush=True)
        out[name] = {}
        for k in KS:
            out[name][k] = lc.report(f"재정렬 후보 {k}", name, ranks[20], ranks[k])
            out[name][k].pop("ranks")
    (EVAL / "runs" / "topk_rerank.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
