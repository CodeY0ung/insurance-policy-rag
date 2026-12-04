"""질문 묶음의 난이도 통계(집계값만 출력). 대회 질문은 코드로만 읽고 문장은 출력·저장하지 않는다.
  .venv-gpu\Scripts\python.exe -I -X utf8 eval\question_profile.py
지표: 글자 수, 존댓말 비율, 특약 이름 포함 비율, 숫자 포함 비율, 약관 겹침(질문 2-gram 중 가장 비슷한 약관 단위에 든 비율 = 낮을수록 일상어로 바꿔 물음)
"""
import json
import statistics
import sys
from pathlib import Path

EVAL = Path(__file__).resolve().parent
ROOT = EVAL.parent
sys.path.insert(0, str(EVAL))
sys.path.insert(0, str(ROOT / "contest"))
import build_eval  # noqa: E402
import scorer  # noqa: E402
import tree  # noqa: E402

SETS = {"대회": ROOT / "contest" / "submission_template.json", "v4(대회 말투)": EVAL / "v4" / "set.json",
        "dev": EVAL / "v2" / "dev.json", "학습용": EVAL / "train" / "set.json", "학습2(Run27)": EVAL / "train2" / "set.json"}


def questions(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    data = data["results"] if isinstance(data, dict) else data
    return [d["question"] for d in data]


def pct(values, p):
    values = sorted(values)
    return values[min(len(values) - 1, int(p * len(values)))]


def main():
    units = [set(scorer.bigrams(u["body"])) for u in tree.units(True)]
    riders = sorted({build_eval.short_name(u["rider"]) for u in tree.units(True) if u["rider"] != "주계약"}, key=len, reverse=True)
    print(f"{'묶음':<12}{'n':>5}{'글자수 25/50/75%':>20}{'존댓말':>8}{'특약명':>8}{'숫자':>7}{'약관겹침 25/50/75%':>24}")
    for name, path in SETS.items():
        qs = questions(path)
        lens = [len(q) for q in qs]
        polite = sum(q.rstrip(" ?.!").endswith(("요", "니다", "까")) for q in qs) / len(qs)
        named = sum(any(r in q for r in riders) for q in qs) / len(qs)
        digit = sum(any(c.isdigit() for c in q) for q in qs) / len(qs)
        overlap = []
        for q in qs:
            g = set(scorer.bigrams(q))
            overlap.append(max(len(g & u) for u in units) / max(1, len(g)))
        print(f"{name:<12}{len(qs):>5}{pct(lens, .25):>7}/{pct(lens, .5)}/{pct(lens, .75):<8}{polite:>8.2f}{named:>8.2f}{digit:>7.2f}"
              f"{pct(overlap, .25):>10.2f}/{pct(overlap, .5):.2f}/{pct(overlap, .75):.2f}", flush=True)


if __name__ == "__main__":
    main()
