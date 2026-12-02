"""Run 26 3단계 평가: 미세조정한 KURE-nano로 후보 20개를 재정렬해 v4/v3/dev 상위 5 점수를 nano 순서와 비교한다.
  HF_HUB_OFFLINE=1 .venv-gpu\Scripts\python.exe -I -X utf8 eval\eval_ft_rerank.py
"""
import json
import random
import sys
from pathlib import Path

import torch

EVAL = Path(__file__).resolve().parent
sys.path.insert(0, str(EVAL))
import scorer  # noqa: E402
import train_rerank as tr  # noqa: E402

SETS = [("v4", EVAL / "v4" / "set.json"), ("image_tune", EVAL / "v3" / "image_tune.json"), ("dev", EVAL / "v2" / "dev.json")]


def rr(rank):
    return 1 / rank if rank else 0.0


def boot(diff, n=10000, seed=7):
    rng = random.Random(seed)
    m = len(diff)
    means = sorted(sum(diff[rng.randrange(m)] for _ in range(m)) / m for _ in range(n))
    return means[int(0.025 * n)], means[int(0.975 * n)]


def main():
    from sentence_transformers import CrossEncoder
    model = CrossEncoder(str(EVAL / "runs" / "kure_ft" / "best"), device="cuda", max_length=512, local_files_only=True)
    out = {}
    for name, path in SETS:
        data = tr.load(path, ("llm_candidates_top20.json", name))
        new, old = tr.rank_metrics(model, data)
        d = [rr(a) - rr(b) for a, b in zip(new, old)]
        lo, hi = boot(d)
        out[name] = {"nano": scorer.summarize(old), "ft": scorer.summarize(new), "diff": sum(d) / len(d), "ci": [lo, hi],
                     "up": sum(x > 0 for x in d), "down": sum(x < 0 for x in d)}
        print(name, json.dumps(out[name], ensure_ascii=False), flush=True)
    (EVAL / "runs" / "eval_ft_rerank.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
