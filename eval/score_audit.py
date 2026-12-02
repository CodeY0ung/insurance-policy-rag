"""채점 방식 점검: (1) 제출 파일 passage 길이 분포(질문 문장은 읽지 않음), (2) 문장부호 정의에 따른 판정 민감도.
실행: .venv\Scripts\python.exe -I -X utf8 eval\score_audit.py
"""
import json
import sys
import unicodedata
from collections import Counter
from pathlib import Path

EVAL = Path(__file__).resolve().parent
ROOT = EVAL.parent
sys.path.insert(0, str(ROOT / "contest")); sys.path.insert(0, str(EVAL))
import scorer  # noqa: E402

# (1) 제출 파일: contexts의 길이·중복만 집계한다. question 항목은 접근하지 않는다.
sub = json.loads((ROOT / "contest" / "submission_tree_kure40_arctic_llm20.json").read_text(encoding="utf-8"))
rows = sub if isinstance(sub, list) else sub.get("submissions") or sub.get("results") or list(sub.values())
lengths, counts, dup_rows = [], Counter(), 0
for r in rows:
    ctx = [c if isinstance(c, str) else c.get("text", "") for c in r["contexts"]]
    counts[len(ctx)] += 1
    lengths += [len(c) for c in ctx]
    norm = [scorer.normalize(c) for c in ctx]
    if len({n[:120] for n in norm}) < len(norm):
        dup_rows += 1
print("질문 수", len(rows), "| 질문당 passage 수 분포", dict(counts))
lengths.sort(); n = len(lengths)
print(f"passage {n}개: 길이 평균 {sum(lengths)/n:.0f}, 중앙 {lengths[n//2]}, 최소 {lengths[0]}, 최대 {lengths[-1]}")
print(f"  500자 초과 {sum(l > 500 for l in lengths)}개, 150자 미만 {sum(l < 150 for l in lengths)}개, 300자 미만 {sum(l < 300 for l in lengths)}개")
print(f"  앞 120자(정규화)가 같은 passage가 한 질문 안에 있는 질문 수: {dup_rows}")

# (2) 정규화 변형: 현재(공백+P 범주 제거) vs 엄격(문자·숫자만 남김) vs 느슨(공백만 제거)
def norm_a(t): return scorer.normalize(t)
def norm_b(t):
    t = unicodedata.normalize("NFKC", t); return "".join(c for c in t if unicodedata.category(c)[0] in "LN")
def norm_c(t):
    t = unicodedata.normalize("NFKC", t); return "".join(c for c in t if not c.isspace())
def cov(norm, gold, passage):
    g = Counter(norm(gold)[i:i + 2] for i in range(len(norm(gold)) - 1))
    p = Counter(norm(passage)[i:i + 2] for i in range(len(norm(passage)) - 1))
    tot = sum(g.values())
    return sum((g & p).values()) / tot if tot else 0
import tree  # noqa: E402
import pipeline  # noqa: E402
wins = []
for u in tree.units(True):
    wins += [{"text": w["text"], "page": w["page"], "rider": w["rider"]} for w in u["windows"]]
wins += [{"text": c["text"][:500], "page": c["page"], "rider": c["rider"]} for c in pipeline.make_chunks({**pipeline.BASE, "clean": False})]
SETS = {"v4": EVAL / "v4" / "set.json", "image_tune": EVAL / "v3" / "image_tune.json", "dev": EVAL / "v2" / "dev.json"}
for name, path in SETS.items():
    items = json.loads(path.read_text(encoding="utf-8"))
    flips = {"엄격": 0, "느슨": 0}; low = {"A": 0, "B": 0, "C": 0}
    for it in items:
        best = {}
        for k, f in (("A", norm_a), ("B", norm_b), ("C", norm_c)):
            top = 0
            for ev in it["evidences"]:
                page = int(ev.get("page") or 0)
                for w in wins:
                    if abs(w["page"] - page) <= 1 and (not it.get("rider_specified") or w["rider"] == ev["rider"]):
                        top = max(top, cov(f, ev["text"], w["text"]))
            best[k] = top
        flips["엄격"] += (best["A"] >= .7) != (best["B"] >= .7)
        flips["느슨"] += (best["A"] >= .7) != (best["C"] >= .7)
        for k in best:
            low[k] += best[k] < .8
    print(f"{name} {len(items)}문항: 판정이 달라진 문항 {flips} | 최고 담김 0.8 미만 문항 수 {low}", flush=True)
