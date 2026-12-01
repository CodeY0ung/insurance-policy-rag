"""고객 말투 문항의 2차 작업: 검수 사유를 반영해 한 번 고치고 새 호출의 Opus가 다시 검수한다.

실행:  .venv\\Scripts\\python.exe -I -X utf8 eval\\revise_customer.py
- 검색 결과나 점수를 보기 전의 작업이다. 대회 질문은 읽지도 보내지도 않는다.
- 정답 위치 자동 확장은 coverage 0.98 이상만 인정한다. 0.85 기준은 문장 틀만 같은 다른 치료의 조항까지 넣었다.
- 수정은 한 번뿐이고, 2차 검수에서 pass가 아니면 쓰지 않는다. 결과: eval/customer_revised.json
"""
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_customer as C  # noqa: E402
import build_eval as B  # noqa: E402

STRICT = 0.98
OUT = B.EVAL / "customer_revised.json"
# 1차 pass였지만 Claude가 확인해 다시 보낸 문항
CLAUDE_FLAGS = {
    "u24": "주계약 74쪽 '제36조 분쟁의 조정'(금융감독원장에게 조정 신청)도 이 질문의 답이 되는데 근거에 없고, "
           "지금 근거(제3자 의견)와는 다른 해결 방법이다. 두 방법 중 하나만 정답이 되도록 질문을 좁히거나 모두 반영한다.",
}

REVISE_RULES = C.GENERATE_RULES + """

이번 작업은 검수에서 지적받은 문항의 수정이다. 각 문항의 '검수 사유'를 모두 해결한다.
- 조건·예외에 따라 답이 뒤집히면, 근거 구간을 그 단서까지 넓히거나 질문에 조건(예: 원인)을 밝힌다.
- 질문은 여전히 고객이 칠 법한 짧은 말이어야 한다. 55자를 넘기지 않는다.
- 해결할 수 없으면 skip=true."""


def strict_places(candidate):
    candidate["evidences"] = [p for p in candidate["evidences"] if p["coverage"] >= STRICT]
    return candidate


def mentioned_pages(text, pages):
    return {int(n) for n in re.findall(r"(\d{2,3})\s*쪽", text) if int(n) in pages}


def main():
    _, pages, second, starts = B.load_pages()
    first = json.loads(C.OUT.read_text(encoding="utf-8"))
    accepted, targets = [], []
    for c in first["candidates"]:
        if c["check"]["verdict"] == "pass" and c["id"] not in CLAUDE_FLAGS:
            accepted.append({**strict_places(c), "round": 1})
        elif c["check"]["verdict"] != "reject":
            targets.append(c)

    item_schema = {"slot": {"type": "string"}, "skip": {"type": "boolean"}, "skip_reason": {"type": "string"},
                   "question": {"type": "string"}, "answer": {"type": "string"},
                   "evidences": {"type": "array", "items": {
                       "type": "object", "properties": {"page": {"type": "integer"}, "text": {"type": "string"}},
                       "required": ["page", "text"]}}}
    shown, revised = {}, {}
    for batch, start in enumerate(range(0, len(targets), 3), 1):
        parts = [REVISE_RULES]
        for c in targets[start:start + 3]:
            reason = CLAUDE_FLAGS.get(c["id"]) or f"{c['check']['problem']} 누락: {c['check'].get('missed', '')}"
            shown[c["id"]] = sorted(set(c["shown_pages"]) | mentioned_pages(reason, pages)
                                    | {e["page"] for e in c["source_evidences"]})
            old = "\n".join(f"- {e['page']}쪽: {e['text']}" for e in c["source_evidences"])
            parts.append(f"\n=== 주제 {c['id']} (slot): {c['topic']} ===\n이전 질문: {c['question']}\n이전 근거:\n{old}\n"
                         f"검수 사유: {reason}\n{C.page_block(shown[c['id']], pages, starts)}")
        reply = B.call(C.MODEL, "\n".join(parts), B.object_schema(item_schema), f"customer_revise_{batch}")
        revised.update({i["slot"]: i for i in reply["items"]})

    candidates, dropped = [], []
    for c in targets:
        problems, candidate = C.check(c["id"], revised.get(c["id"]), shown[c["id"]], pages, second, starts)
        if candidate:
            candidate = strict_places(candidate)
            candidate["shown_pages"] = sorted(set(shown[c["id"]]) | {e["page"] for e in candidate["source_evidences"]})
            candidates.append({**candidate, "topic": c["topic"], "round": 2})
        else:
            dropped.append({"id": c["id"], "topic": c["topic"], "problems": problems,
                            "generated": revised.get(c["id"])})

    schema = B.object_schema({"slot": {"type": "string"}, "natural": {"type": "boolean"},
                              "each_sufficient": {"type": "boolean"}, "consistent": {"type": "boolean"},
                              "single_meaning": {"type": "boolean"}, "missed": {"type": "string"},
                              "verdict": {"type": "string", "enum": ["pass", "revise", "reject"]},
                              "problem": {"type": "string"}})
    verdicts = {}
    for batch, start in enumerate(range(0, len(candidates), 3), 1):
        parts = [C.VERIFY_RULES]
        for c in candidates[start:start + 3]:
            listed = "\n".join(f"[근거 {n}] {e['page']}쪽: {e['text']}" for n, e in enumerate(c["source_evidences"], 1))
            where = ", ".join(f"{p['rider']} {p['page']}쪽" for p in c["evidences"])
            visible = sorted(set(c["shown_pages"]) | {p["page"] for p in c["evidences"]})  # 인정 위치 쪽도 보여 준다
            parts.append(f"\n=== 문항 {c['id']} (slot) ===\n질문: {c['question']}\n{listed}\n"
                         f"인정 위치 목록: {where}\n{C.page_block(visible, pages, starts)}")
        reply = B.call(C.MODEL, "\n".join(parts), schema, f"customer_reverify_{batch}")
        verdicts.update({i["slot"]: i for i in reply["items"]})
    for c in candidates:
        c["check"] = verdicts.get(c["id"], {"verdict": "reject", "problem": "검사 응답 없음"})

    print(f"1차 채택 {len(accepted)}개 | 수정 대상 {len(targets)}개 -> 코드 검사 통과 {len(candidates)}, 탈락 {len(dropped)}")
    print("2차 검수 판정:", dict(Counter(c["check"]["verdict"] for c in candidates)))
    for d in dropped:
        print("  탈락", d["id"], "; ".join(d["problems"])[:200])
    OUT.write_text(json.dumps({"accepted_round1": accepted, "round2": candidates, "dropped_round2": dropped},
                              ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
