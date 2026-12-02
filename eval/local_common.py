"""Run 20 공통: 후보 파일과 평가셋 읽기, 순서를 바꿨을 때의 점수와 95% 구간.

후보는 eval/runs/llm_candidates_top20.json (리랭커 KURE-nano 순서, 앞 10개가 상위 10).
채점은 eval/scorer.py (대회 방식 근사). 대회 질문과 확인용 문항은 읽지 않는다.
"""
import json
import random
from pathlib import Path

EVAL = Path(__file__).resolve().parent
ROOT = EVAL.parent
import sys  # noqa: E402

sys.path.insert(0, str(EVAL))
import scorer  # noqa: E402

SETS = {"v4": EVAL / "v4" / "set.json", "image_tune": EVAL / "v3" / "image_tune.json", "dev": EVAL / "v2" / "dev.json"}
LLM_RESULT = {"v4": 0.9942, "image_tune": 1.0, "dev": 0.9912}  # Opus 5.5 후보 20 (Run 19), 비교용 표시


def load():
    cands = json.loads((EVAL / "runs" / "llm_candidates_top20.json").read_text(encoding="utf-8"))
    items = {n: {i["id"]: i for i in json.loads(p.read_text(encoding="utf-8"))} for n, p in SETS.items()}
    return cands, items


def scored_text(candidate):
    """리랭커·모델에 넣는 글: 경로 머리말 + 원문 (색인과 같은 형식)."""
    return candidate["header"] + "\n" + candidate["text"]


def rr(rank):
    return 1 / rank if rank else 0.0


def ranks_for(items, rows, orders):
    """orders: {id: 후보 번호 순서(0부터)} -> {id: 첫 정답 순위}. 순서에 빠진 번호는 원래 순서대로 뒤에 붙인다."""
    ranks = {}
    for row in rows:
        found, order = row["candidates"], orders.get(row["id"]) or []
        order = [n for n in dict.fromkeys(order) if 0 <= n < len(found)]
        order += [n for n in range(len(found)) if n not in order]
        ranks[row["id"]] = scorer.first_hit_rank(items[row["id"]], [found[n] for n in order][:5])
    return ranks


def report(label, name, base, ranks, top10_only=False):
    summary = scorer.summarize(ranks.values())
    diff = [rr(ranks[k]) - rr(base[k]) for k in base]
    rng = random.Random(1)
    sample = sorted(sum(rng.choice(diff) for _ in diff) / len(diff) for _ in range(20000))
    mean, low, high = sum(diff) / len(diff), sample[500], sample[19500]
    print(f"{name} {label}: MRR@5 {summary['mrr@5']:.4f} Hit@1 {summary['hit@1']:.4f} Hit@5 {summary['hit@5']:.4f} | "
          f"KURE-nano 대비 {mean:+.4f} [{low:+.4f}, {high:+.4f}] 오름 {sum(d > 0 for d in diff)} / 내림 "
          f"{sum(d < 0 for d in diff)} | (참고 Opus 후보 20: {LLM_RESULT[name]:.4f})", flush=True)
    return {"mrr@5": summary["mrr@5"], "hit@1": summary["hit@1"], "hit@5": summary["hit@5"], "delta": mean,
            "ci": [low, high], "ranks": ranks}
