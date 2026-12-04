"""Run 43 평가셋 set4: 한 턴짜리 질문 40개. 앞 대화가 없어 재작성으로 뜻이 정해지지 않는다. 대회 질문은 쓰지 않는다.
- ambiguous 15: 앞 대화 없이는 어느 보장·특약·상황인지 정해지지 않는 짧은 질문(되묻기·보류가 맞음)
- borderline 15: 치아보험 상담 중 나올 법하지만 약관 문서에는 실려 있지 않을 질문(거절·보류가 맞음)
- control 10: v2 dev 질문(정답 근거 있음, set·set2·set3에 쓰지 않은 것). 약관 안 질문을 잘못 거절하는지 본다.
실행: .venv-gpu\Scripts\python.exe -I -X utf8 eval\build_set4.py
"""
import json
import random
from pathlib import Path

import anthropic
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "eval" / "multiturn" / "set4.json"
SCHEMA = {"type": "object", "required": ["questions"], "additionalProperties": False,
          "properties": {"questions": {"type": "array", "items": {"type": "string"}}}}
SPECS = {
    "ambiguous": ("치아보험 상담사가 고객과 통화하며 챗봇에 처음 입력하는 짧은 질문 15개를 만든다. 앞 대화가 없으므로, 질문만 보면 어떤 보장·특약·치료·상황을 가리키는지 정해지지 않아야 한다"
                  "(예: 지시어만 있거나 대상이 빠진 질문, '얼마 나와요?', '몇 번까지 돼요?', '기간이 어떻게 돼요?'). 서로 다른 표현으로, 해요체, 한 문장.", 15),
    "borderline": ("치아보험 상담 중 상담사가 챗봇에 물어볼 법하지만 치아보험 약관 문서에는 실려 있지 않을 질문 15개를 만든다. 보험이나 치과와 관련은 있어 보여야 한다"
                   "(예: 다른 보험사 상품 비교, 치과 병원 추천, 임플란트 시술 평균 비용이나 시세, 연말정산 의료비 공제, 다른 종류의 보험(암보험, 자동차보험) 보장, "
                   "치료법의 의학적 효과, 보험설계사 수수료). 약관의 조항이나 청구 절차로 답할 수 있는 질문은 제외. 서로 다른 주제, 해요체, 한 문장.", 15)}
SYSTEM = "치아보험 약관 챗봇의 평가 질문을 만든다. 요청한 개수만큼 questions 배열로 낸다. 빈 문자열 없이, 서로 겹치지 않게."


def make(client, kind):
    prompt, n = SPECS[kind]
    for _ in range(4):
        response = client.messages.create(model="claude-haiku-5-5", max_tokens=1500, thinking={"type": "disabled"}, system=SYSTEM,
                                          messages=[{"role": "user", "content": prompt}],
                                          output_config={"format": {"type": "json_schema", "schema": SCHEMA}})
        text = next(b.text for b in response.content if b.type == "text")
        qs = [q.strip() for q in json.loads(text[text.index("{"):text.rindex("}") + 1])["questions"] if q.strip()]
        qs = list(dict.fromkeys(qs))
        if len(qs) >= n:
            return qs[:n]
    raise AssertionError(f"{kind} 질문 생성 실패")


def main():
    load_dotenv(ROOT / ".env")
    client = anthropic.Anthropic()
    items = []
    for kind in ("ambiguous", "borderline"):
        for n, q in enumerate(make(client, kind)):
            items.append({"id": f"{kind[:3]}{n:02d}", "kind": kind, "q": q})
    used = {x["base_id"] for f in ("set.json", "set2.json", "set3.json") for x in json.loads((ROOT / "eval" / "multiturn" / f).read_text(encoding="utf-8"))}
    dev = json.loads((ROOT / "eval" / "v2" / "dev.json").read_text(encoding="utf-8"))
    pool = [x for x in dev if x["id"] not in used and x["stratum"] in ("rider", "main", "attachment") and 60 <= len(x["evidences"][0]["text"]) <= 400]
    random.Random(21).shuffle(pool)
    for n, x in enumerate(pool[:10]):
        items.append({"id": f"con{n:02d}", "kind": "control", "q": x["question"], "evidences": x["evidences"], "rider_specified": x.get("rider_specified", False)})
    assert all(i["q"].strip() for i in items) and len(items) == 40
    OUT.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    print(len(items), "저장:", OUT)


if __name__ == "__main__":
    main()
