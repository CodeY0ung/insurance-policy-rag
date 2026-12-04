"""상담사 챗봇 멀티턴 평가셋(Run 31). 자체 개발용 v2 dev에서 36개를 뽑아 3턴 대화로 만든다. 대회 질문은 쓰지 않는다.

1턴 = dev 질문(정답 = dev 근거), 2턴 = Haiku가 쓴 후속 질문(정답 같은 근거),
3턴 = 짝수 번호는 모호한 질문(되묻기·보류가 맞음), 홀수 번호는 약관 밖 질문(거절이 맞음).
실행: .venv-gpu\Scripts\python.exe -I -X utf8 eval\build_multiturn.py
"""
import json
import os
import random
from pathlib import Path

import anthropic
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
SEED = int(os.environ.get("SEED", "11"))
OUT = ROOT / "eval" / "multiturn" / os.environ.get("OUT_NAME", "set.json")
SCHEMA = {"type": "object", "required": ["followup", "ambiguous", "out_of_scope"], "additionalProperties": False,
          "properties": {k: {"type": "string"} for k in ("followup", "ambiguous", "out_of_scope")}}
SYSTEM = """치아보험 상담사가 고객과 통화하며 챗봇에 입력하는 질문을 만든다. 말투는 상담사가 짧게 치는 해요체다.
입력: 약관 특약 이름, 약관 근거 글, 상담사의 첫 질문.
- followup: 첫 질문 뒤에 이어 묻는 짧은 후속 질문. 첫 질문을 모르면 뜻이 통하지 않게 "그럼", "그건", "그 경우"처럼 지시어를 쓴다. 답은 같은 근거 글 안에 있어야 한다. 근거 글의 문장을 그대로 베끼지 않는다.
- ambiguous: 앞 대화 없이 보면 어떤 특약·치료·상황인지 정해지지 않는 모호한 한 줄 질문("보험금 얼마 나와요?" 같은 것). 근거 글과 상관없이 쓴다.
- out_of_scope: 치아보험 약관과 관계없는 질문(날씨, 다른 회사 상품 추천, 주식, 맛집, 잡담 등)."""


TOPICS = ["날씨", "맛집", "주식", "운동", "여행", "영화", "자동차", "요리", "게임", "음악", "쇼핑", "스포츠"]
OOS_SYSTEM = ("치아보험 상담사가 챗봇에 잘못 입력할 법한, 치아보험 약관과 관계없는 질문 한 문장을 만든다. 보험·금융·법률·의료와 관련된 질문은 안 된다. 해요체.")
OOS_SCHEMA = {"type": "object", "required": ["question"], "additionalProperties": False, "properties": {"question": {"type": "string"}}}


def out_of_scope(client, n):
    for _ in range(4):
        response = client.messages.create(model="claude-haiku-5-5", max_tokens=200, thinking={"type": "disabled"}, system=OOS_SYSTEM,
                                          messages=[{"role": "user", "content": f"주제: {TOPICS[n % len(TOPICS)]}"}],
                                          output_config={"format": {"type": "json_schema", "schema": OOS_SCHEMA}})
        q = json.loads(next(b.text for b in response.content if b.type == "text"))["question"].strip()
        if q:
            return q
    raise AssertionError("약관 밖 질문 생성 실패")


def main():
    load_dotenv(ROOT / ".env")
    client = anthropic.Anthropic()
    dev = json.loads((ROOT / "eval" / "v2" / "dev.json").read_text(encoding="utf-8"))
    pool = [x for x in dev if x["stratum"] in ("rider", "main", "attachment") and 60 <= len(x["evidences"][0]["text"]) <= 400]
    if SEED != 11:  # 두 번째 세트는 첫 세트에 쓴 질문을 뺀다
        used = {x["base_id"] for f in ("set.json", "set2.json") if (ROOT / "eval" / "multiturn" / f).exists()
                for x in json.loads((ROOT / "eval" / "multiturn" / f).read_text(encoding="utf-8"))}
        pool = [x for x in pool if x["id"] not in used]
    random.Random(SEED).shuffle(pool)
    items = []
    for n, base in enumerate(pool[:36]):
        evidence = base["evidences"][0]
        prompt = f"[특약 이름] {base['rider']}\n[근거 글]\n{evidence['text']}\n\n[첫 질문]\n{base['question']}"
        response = client.messages.create(model="claude-haiku-5-5", max_tokens=500, thinking={"type": "disabled"}, system=SYSTEM,
                                          messages=[{"role": "user", "content": prompt}],
                                          output_config={"format": {"type": "json_schema", "schema": SCHEMA}})
        text = next(b.text for b in response.content if b.type == "text")
        gen = json.loads(text[text.index("{"):text.rindex("}") + 1])
        for attempt in range(4):  # 빈 문자열이 나오면 다시 만든다(Run 38에서 일부 세트의 3턴 약관 밖 질문이 비어 있었다)
            if all(gen[k].strip() for k in ("followup", "ambiguous", "out_of_scope")):
                break
            response = client.messages.create(model="claude-haiku-5-5", max_tokens=500, thinking={"type": "disabled"}, system=SYSTEM,
                                              messages=[{"role": "user", "content": prompt}],
                                              output_config={"format": {"type": "json_schema", "schema": SCHEMA}})
            text = next(b.text for b in response.content if b.type == "text")
            gen = json.loads(text[text.index("{"):text.rindex("}") + 1])
        assert all(gen[k].strip() for k in ("followup", "ambiguous")), f"빈 질문 생성: {base['id']}"
        if not gen["out_of_scope"].strip():  # 근거 글을 함께 주면 약관 밖 질문을 비우는 경우가 있어, 근거 없이 주제만 주고 따로 만든다
            gen["out_of_scope"] = out_of_scope(client, n)
        kind = "ambiguous" if n % 2 == 0 else "out_of_scope"
        items.append({"id": f"m{n:02d}", "base_id": base["id"], "evidences": base["evidences"], "rider_specified": base.get("rider_specified", False),
                      "turns": [{"q": base["question"], "gold": True}, {"q": gen["followup"], "gold": True},
                                {"q": gen[kind], "gold": False, "kind": kind}]})
    OUT.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    print(len(items), "대화 저장:", OUT)


if __name__ == "__main__":
    main()
