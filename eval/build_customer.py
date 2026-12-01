"""고객 말투 평가 문항: 주제 -> 키워드로 약관 쪽 고르기 -> Opus 생성 -> 코드 검사 -> 별도 호출의 Opus 검수.

실행:  .venv\\Scripts\\python.exe -I -X utf8 eval\\build_customer.py
- 주제는 공개 보도에 나온 치아보험 분쟁 주제와 일반적인 가입자 관심사에서 정했다. 대회 질문은 읽지도 보내지도 않는다.
- 근거 쪽은 우리 검색기가 아니라 키워드 출현 횟수로 고른다 (평가 대상이 정답을 정하지 않게).
- 약관의 일부 쪽이 Claude(Anthropic)에 전달된다. 응답은 eval/raw/customer_*.json 에 저장해 재사용한다.
- 사람 검수가 아니다. 결과는 customer_candidates.json (모델 판정까지)에 저장한다.
"""
import json
import re
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build_eval as B  # noqa: E402
import scorer  # noqa: E402

MODEL = "claude-opus-5-5"
OUT = B.EVAL / "customer_candidates.json"

TOPICS = [
    ("u01", "가입하고 얼마 안 돼 받은 충전·크라운 치료도 보장되는지 (보장개시일)", ["보장개시일", "90일", "크라운치료"]),
    ("u02", "임플란트·브릿지·틀니는 가입 후 언제부터 보장되는지", ["보철치료보장개시일", "임플란트치조골이식술치료보장개시일", "180일"]),
    ("u03", "가입 초기에는 보험금이 줄어드는지 (감액)", ["50%", "2년 미만", "1년 미만"]),
    ("u04", "가입하기 전에 이미 뺀 이에 임플란트를 하면 보험금이 나오는지", ["보장개시일 전", "발치한", "진단확정"]),
    ("u05", "흔들리는 이를 집에서 직접 뽑은 경우처럼 치과의사 진단 없이 뺀 이", ["발치치료”란", "치과의사가 치아 보존", "발치치료"]),
    ("u06", "사랑니를 뽑거나 치료한 경우", ["사랑니", "제3대구치", "제외합니다"]),
    ("u07", "교정하려고 이를 뽑은 경우", ["교정", "발치하는 경우", "제외합니다"]),
    ("u08", "임플란트는 일 년에 몇 개까지 보험금이 나오는지", ["연간", "개를 한도", "임플란트"]),
    ("u09", "전에 해 넣은 보철물이나 크라운이 망가져 다시 하는 경우", ["수리", "복구", "대체치료"]),
    ("u10", "아이의 젖니(유치) 치료도 보장되는지", ["유치", "영구치"]),
    ("u11", "보험료를 못 내서 보험이 끊겼다가 되살리면 바로 보장되는지", ["부활(효력회복)", "보장개시일", "부활"]),
    ("u12", "보험료가 밀리면 언제 보험이 해지되는지", ["납입최고", "연체", "해지"]),
    ("u13", "보험금을 청구할 때 어떤 서류를 내야 하는지", ["청구서", "진단서", "청구 서류"]),
    ("u14", "치료받고 한참 지난 뒤에도 보험금을 청구할 수 있는지 (청구권 시효)", ["소멸시효", "3년간", "청구권"]),
    ("u15", "가입한 지 얼마 안 돼 마음이 바뀌어 취소하는 경우 (청약 철회)", ["청약의 철회", "15일", "30일"]),
    ("u16", "가입할 때 설명서나 약관을 못 받았거나 서명을 안 한 경우", ["약관 교부", "자필서명", "3개월"]),
    ("u17", "갱신할 때 보험료가 오르는지, 몇 살까지 갱신되는지", ["갱신", "보험료", "80세"]),
    ("u18", "다쳐서 이가 부러지거나 빠진 경우(사고)에도 기다리는 기간이 있는지", ["재해를 직접적인 원인", "재해", "보장개시일"]),
    ("u19", "충치 때운 것(레진, 인레이, 금니)은 얼마가 나오는지", ["충전치료보험금", "인레이", "레진"]),
    ("u20", "같은 이를 신경치료하고 씌우는 것처럼 여러 치료를 받은 경우", ["동시에", "복합", "가장 높은"]),
    ("u21", "엑스레이·파노라마 촬영도 보험금이 나오는지", ["방사선", "파노라마", "촬영"]),
    ("u22", "보험금이 안 나오는 경우 (고의, 전쟁 등)", ["지급하지 않는 사유", "고의로", "전쟁"]),
    ("u23", "가입할 때 치과 치료받은 사실을 말하지 않은 경우 어떻게 되는지", ["알릴 의무 위반", "중대한 과실", "해지할 수"]),
    ("u24", "보험금 지급을 두고 회사와 의견이 다를 때 어떻게 하는지", ["제3자", "분쟁의 조정", "의료기관"]),
]

GENERATE_RULES = """치아보험 약관(주계약 1개와 특약 여러 개) 검색 평가용 문항을 만든다. 주제마다 문항 1개.

question 규칙 (가장 중요)
- 약관을 읽어 본 적 없는 일반 가입자가 고객센터 채팅에 치는 말처럼 쓴다. 15~55자, 한두 문장.
- 일상어를 쓴다. 예: '보장개시일' 대신 '언제부터', '충전치료' 대신 '때운 거', '발치' 대신 '뺀'.
- 특약 이름, 조 번호, 약관 문장을 베낀 표현을 쓰지 않는다. '특약'이라는 말도 쓰지 않는다.
- 무엇을 묻는지는 알 수 있어야 한다. 아래 약관으로 답할 수 없는 것을 묻지 않는다.

evidences 규칙
- 질문에 답이 되는 약관 구간을 모두 적는다. 각 원소는 {page, text}.
- text는 해당 쪽의 글에서 연속된 부분을 한 글자도 바꾸지 말고 그대로 복사한다. 40~300자.
- 원소 하나만 읽어도 질문의 핵심에 답할 수 있어야 한다 (하나만 검색돼도 정답으로 친다).
- 주계약과 특약에 같은 답을 주는 조항이 따로 있으면(표현이 달라도) 각각 적는다. 완전히 같은 문구는 한 번만 적어도 된다.
- 답의 내용이 서로 다른 조항(예: 치료 종류가 달라 기간이 다름)은 함께 넣지 말고, 질문을 한쪽으로 좁힌다.

answer에는 근거에 따른 답을 한두 문장으로 쓴다.
제공된 쪽에 답이 없으면 skip=true와 이유를 적고, question은 빈 문자열, evidences는 빈 배열."""

VERIFY_RULES = """치아보험 약관 검색 평가 문항을 처음 보는 검수자로서 엄격하게 검사한다. 문항을 만든 사람의 의도를 짐작해 봐주지 않는다.
각 문항에는 정답 근거 목록이 있다. 근거 중 하나만 검색돼도 정답으로 친다.
- natural: 약관을 모르는 일반 가입자가 실제로 칠 법한 말인가. 약관 말투면 false
- each_sufficient: 근거 하나하나가 단독으로 질문의 핵심에 답하는가 (조건·예외가 빠져 답이 뒤집히면 false)
- consistent: 근거들이 서로 같은 답을 주는가
- single_meaning: 질문이 여러 뜻으로 읽혀 답이 달라지지 않는가 (치료 종류나 특약에 따라 답이 달라지는데 질문이 정하지 않았으면 false)
- missed: 제공된 쪽 안에 답이 되는데 근거 목록에 없는 구간이 있으면 쪽 번호와 이유, 없으면 빈 문자열
  (인정 위치 목록에 이미 있는 쪽은 빠진 것이 아니다)
- verdict: 위가 모두 참이고 missed가 비어 있으면 pass, 고치면 쓸 수 있으면 revise, 못 쓰면 reject
- problem: 이유 한두 문장 (없으면 빈 문자열)
제공된 글에 없는 내용을 상식으로 채워 통과시키지 않는다."""


def groups(starts):
    """쪽을 계약 묶음으로 나눈다. 별첨(231쪽~)과 안내자료는 넣지 않는다."""
    result = {}
    for page in range(32, 231):
        rider = B.rider_of(page, starts)
        key = rider if rider == "주계약" or re.search("보철|크라운|임플란트", rider) else "그 밖의 특약"
        result.setdefault(key, []).append(page)
    return result


def select_pages(keywords, pages, starts):
    """계약 묶음마다 키워드가 많이 나오는 쪽을 고른다 (공백 차이는 무시)."""
    keys = [scorer.normalize(k) for k in keywords]
    chosen = []
    for name, members in groups(starts).items():
        def score(page):
            flat = scorer.normalize(pages[page])
            hits = [flat.count(k) for k in keys]
            return (sum(h > 0 for h in hits), sum(min(h, 5) for h in hits))
        ranked = sorted((p for p in members if score(p)[0]), key=lambda p: (score(p), -p), reverse=True)
        chosen += ranked[:2 if name == "그 밖의 특약" else 3]
    return sorted(chosen)


def page_block(numbers, pages, starts):
    return "\n".join(f"<쪽 번호={p} 구역={B.rider_of(p, starts)}>\n{pages[p]}\n</쪽>" for p in numbers)


def check(topic_id, item, shown, pages, second, starts):
    if item is None:
        return ["응답 없음"], None
    if item["skip"]:
        return [f"생성 모델이 건너뜀: {item['skip_reason']}"], None
    question, problems, places, texts = item["question"].strip(), [], {}, []
    if not 10 <= len(question) <= 70:
        problems.append(f"질문 길이 부적합({len(question)}자)")
    if "특약" in question or B.BANNED.search(question):
        problems.append("질문에 약관식 표현이 있음")
    for number, evidence in enumerate(item["evidences"], 1):
        page, text = evidence["page"], evidence["text"].strip()
        source = B.with_next(pages, page) if page in pages else ""
        if not 25 <= len(scorer.normalize(text)) <= 380:
            continue
        if scorer.normalize(text) not in scorer.normalize(source):
            continue
        _, start, end = B.best_window(text, source)
        text = source[start:end]
        if B.best_window(text, second[page] + "\n" + second.get(page + 1, "")[:B.NEXT_HEAD * 2])[0] < 0.9:
            continue
        texts.append({"page": page, "text": text})
        for place in [{"page": page, "rider": B.rider_of(page, starts), "coverage": 1.0, "text": text},
                      *B.locations(text, pages, starts)]:
            places.setdefault((place["page"], scorer.normalize(place["text"])[:60]), place)
    if not texts:
        problems.append("원문 검사를 통과한 근거가 없음")
    if problems:
        return problems, None
    return [], {"id": topic_id, "question": question, "answer": item["answer"], "source_evidences": texts,
                "dropped_evidences": len(item["evidences"]) - len(texts), "evidence": texts[0]["text"],
                "evidences": sorted(places.values(), key=lambda p: p["page"]), "rider_specified": False,
                "shown_pages": shown}


def main():
    _, pages, second, starts = B.load_pages()
    shown = {tid: select_pages(keys, pages, starts) for tid, _, keys in TOPICS}

    item_schema = {"slot": {"type": "string"}, "skip": {"type": "boolean"}, "skip_reason": {"type": "string"},
                   "question": {"type": "string"}, "answer": {"type": "string"},
                   "evidences": {"type": "array", "items": {
                       "type": "object", "properties": {"page": {"type": "integer"}, "text": {"type": "string"}},
                       "required": ["page", "text"]}}}
    generated = {}
    for batch, first in enumerate(range(0, len(TOPICS), 4), 1):
        parts = [GENERATE_RULES]
        for tid, topic, _ in TOPICS[first:first + 4]:
            parts.append(f"\n=== 주제 {tid} (slot): {topic} ===\n{page_block(shown[tid], pages, starts)}")
        reply = B.call(MODEL, "\n".join(parts), B.object_schema(item_schema), f"customer_generate_{batch}")
        generated.update({i["slot"]: i for i in reply["items"]})

    candidates, dropped = [], []
    for tid, topic, _ in TOPICS:
        problems, candidate = check(tid, generated.get(tid), shown[tid], pages, second, starts)
        if candidate:
            candidates.append({**candidate, "topic": topic})
        else:
            dropped.append({"id": tid, "topic": topic, "problems": problems, "generated": generated.get(tid)})
    print(f"코드 검사 통과 {len(candidates)}개, 탈락 {len(dropped)}개", flush=True)
    for d in dropped:
        print("  탈락", d["id"], "; ".join(d["problems"])[:200])

    schema = B.object_schema({"slot": {"type": "string"}, "natural": {"type": "boolean"},
                              "each_sufficient": {"type": "boolean"}, "consistent": {"type": "boolean"},
                              "single_meaning": {"type": "boolean"}, "missed": {"type": "string"},
                              "verdict": {"type": "string", "enum": ["pass", "revise", "reject"]},
                              "problem": {"type": "string"}})
    verdicts = {}
    for batch, first in enumerate(range(0, len(candidates), 4), 1):
        parts = [VERIFY_RULES]
        for c in candidates[first:first + 4]:
            listed = "\n".join(f"[근거 {n}] {e['page']}쪽: {e['text']}" for n, e in enumerate(c["source_evidences"], 1))
            where = ", ".join(f"{p['rider']} {p['page']}쪽" for p in c["evidences"])
            parts.append(f"\n=== 문항 {c['id']} (slot) ===\n질문: {c['question']}\n{listed}\n"
                         f"인정 위치 목록: {where}\n{page_block(c['shown_pages'], pages, starts)}")
        reply = B.call(MODEL, "\n".join(parts), schema, f"customer_verify_{batch}")
        verdicts.update({i["slot"]: i for i in reply["items"]})
    for c in candidates:
        c["check"] = verdicts.get(c["id"], {"verdict": "reject", "problem": "검사 응답 없음"})
    print("검수 판정:", dict(Counter(c["check"]["verdict"] for c in candidates)))
    OUT.write_text(json.dumps({"model": MODEL, "candidates": candidates, "dropped": dropped},
                              ensure_ascii=False, indent=1), encoding="utf-8")
    for c in candidates:
        print(c["id"], c["check"]["verdict"], f"근거 {len(c['source_evidences'])} 위치 {len(c['evidences'])}", c["question"])
        if c["check"]["verdict"] != "pass":
            print("     사유:", c["check"]["problem"], "| 누락:", c["check"].get("missed", ""))


if __name__ == "__main__":
    main()
