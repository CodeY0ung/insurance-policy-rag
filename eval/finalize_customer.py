"""고객 말투 문항 확정: Opus 검수를 통과한 문항 + Claude가 찾은 누락 정답 위치 -> customer_set.json.

실행:  .venv\\Scripts\\python.exe -I -X utf8 eval\\finalize_customer.py
- 사람 검수가 아니다 (human_review는 비워 둔다).
- 아래 추가 위치는 검색 결과를 보기 전에, 핵심 문구를 전체 쪽에서 찾아 Claude가 읽고 정했다.
  글은 쪽 원문에서 시작·끝 문구 사이를 그대로 잘라 쓴다. 대회 질문은 쓰지 않는다.
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_eval as B  # noqa: E402

# id -> [(쪽, 시작 문구, 끝 문구)]
ADDED = {
    "u05": [(89, "이 특약에 있어서 “영구치발치”란", "영구치를 뽑거나 제거하는 시술을 말합니다."),
            (155, "이 특약에 있어서 “영구치 발치”란", "영구치를 뽑거나 제거하는 시술을 말합니다.")],
    "u09": [(126, "이미 크라운치료를 받은 치아에 대하여 새로운", "크라운치료보험금을 지급합니다.")],
    "u16": [(22, "보험계약자는 다음의 경우 계약이 성립한 날부터", "자필서명(전자서명 포함)을 하지 않은 경우")],
    "u21": [(41, "보험기간 중 피보험자가 「파노라마촬영보장개시일", "파노라마 촬영보험금 (연간 1회 한도)")],
}


def cut(text, first, last):
    """공백·줄바꿈 차이를 무시하고 first부터 last까지를 원문 그대로 자른다. 정확히 한 곳이어야 한다."""
    def loose(phrase):
        return r"\s*".join(map(re.escape, phrase.replace(" ", "")))
    found = list(re.finditer(loose(first) + r".*?" + loose(last), text, re.S))
    if len(found) != 1:
        raise SystemExit(f"구간이 {len(found)}곳: {first}")
    return found[0].group(0)


def main():
    _, pages, _, starts = B.load_pages()
    data = json.loads((B.EVAL / "customer_revised.json").read_text(encoding="utf-8"))
    passed = data["accepted_round1"] + [c for c in data["round2"] if c["check"]["verdict"] == "pass"]
    items = []
    for c in sorted(passed, key=lambda c: c["id"]):
        added = [{"page": p, "rider": B.rider_of(p, starts), "coverage": 1.0, "text": cut(pages[p], a, b),
                  "added_by": "Claude"} for p, a, b in ADDED.get(c["id"], [])]
        items.append({"id": c["id"], "topic": c["topic"], "question": c["question"], "answer": c["answer"],
                      "rider_specified": False, "evidence": c["evidence"], "evidences": c["evidences"] + added,
                      "review": {"model": "claude-opus-5-5", "round": c["round"],
                                 "claude_added_pages": [a["page"] for a in added]},
                      "human_review": None})
    unknown = set(ADDED) - {i["id"] for i in items}
    if unknown:
        raise SystemExit(f"통과하지 않은 문항에 대한 추가 위치: {unknown}")
    (B.EVAL / "customer_set.json").write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    for i in items:
        print(i["id"], f"{i['review']['round']}차", "위치", sorted({p["page"] for p in i["evidences"]}),
              "추가", i["review"]["claude_added_pages"])
        for p in i["evidences"]:
            if p.get("added_by"):
                print("     +", p["page"], " ".join(p["text"].split()))
    print("확정", len(items))


if __name__ == "__main__":
    main()
