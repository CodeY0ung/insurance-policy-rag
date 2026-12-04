"""상담사용 챗봇의 한 턴 처리(Claude Haiku 버전). 과제의 8단계를 코드로 옮긴 것이다. 나중에 같은 단계를 로컬 모델로 바꾼다.

  1 질문 입력(질문 + 대화 + 상담 상태 + 고객 계약 정보)  2 질의 재작성(server.rewrite)  3 의도 분류(Few-shot)
  4 약관 검색(Function calling: search_policy, get_contract)  5 근거 판정(0/1/2, 0점이면 되묻기)
  6 답변 생성(조건 하나씩 대조 + 마크다운 틀)  7 구조화 출력(JSON Schema: answer_status, state_update)  8 화면(index.html)

모든 호출은 Haiku(thinking 끔). 검색은 앱이 실행한다: 모델은 도구 호출만 요청한다.
"""
import datetime
import json
import os
import time
import unicodedata

import prompts

INTENTS = ["coverage", "payment_condition", "exclusion", "procedure", "out_of_scope"]
INTENT_LABEL = {"coverage": "보장 여부", "payment_condition": "지급 조건", "exclusion": "면책·예외", "procedure": "청구·절차",
                "out_of_scope": "약관 밖"}
SOFT_BLOCK = os.environ.get("AGENT_SOFTBLOCK", "1") == "1"  # Run 39: 약관 밖 판정을 근거 판정 뒤로 미룬다(채택, 기본 켬)
MAX_SEARCHES = 3
MAX_SOURCES = 8

INTENT_SYSTEM = """상담사의 질문을 치아보험 약관 질문 유형으로 분류한다. 유형:
- coverage: 어떤 치료·상황이 보장되는지 묻는다.
- payment_condition: 지급 금액, 횟수, 기간, 가입 후 경과 같은 지급 조건을 묻는다.
- exclusion: 면책, 보장하지 않는 경우, 감액, 예외를 묻는다.
- procedure: 청구 서류, 청구 방법, 계약 유지·해지·갱신 같은 절차를 묻는다.
- out_of_scope: 보험·금융·법률과 아무 관계가 없는 질문(날씨, 다른 회사 상품 추천, 주식, 맛집, 잡담 등)만 해당한다.
  치아보험 약관 문서에는 보험 용어(실종선고, 약관 해석 등), 금융소비자 관련 법령, 민법상 상속 순위, 개인정보·분쟁 절차, 의료기관 용어 같은 부속 안내도 실려 있다. 이런 질문은 약관 질문으로 보고 coverage, payment_condition, exclusion, procedure 중 가까운 것으로 분류한다.
  애매하면 out_of_scope로 하지 않는다. 검색 뒤에 근거가 없으면 거절은 그때 한다.
경계 사례:
- "임플란트 몇 개까지 돼요?" -> payment_condition (보장 여부보다 횟수를 묻는다)
- "사고로 이가 깨졌는데 되나요?" -> coverage
- "충치 치료는 왜 안 되나요?" -> exclusion
- "다른 회사 치아보험이 더 좋은가요?" -> out_of_scope
- "실종선고가 뭐예요?" -> procedure (약관 문서에 용어 설명이 실려 있을 수 있다)
- "그럼 2년 지나면요?" -> 앞 대화의 주제를 따른다(대화 기록의 마지막 주제)
needs_contract_info는 답이 가입 시점, 가입한 특약, 갱신 여부 같은 고객 계약 정보에 따라 달라질 것 같으면 true로 한다."""
INTENT_SCHEMA = {"type": "object", "required": ["intent", "needs_contract_info"], "additionalProperties": False, "properties": {
    "intent": {"type": "string", "enum": INTENTS}, "needs_contract_info": {"type": "boolean"}}}

TOOL_SYSTEM = ("너는 치아보험 약관 검색을 담당한다. 상담사의 질문에 답하는 데 필요한 약관 조항을 search_policy로 찾는다. "
               "고객 계약 정보가 답에 영향을 줄 것 같으면 get_contract를 호출한다. 검색은 최대 3번까지 가능하다. "
               "처음 검색에서 질문의 일부만 찾았으면 부족한 부분을 질의를 바꿔 다시 검색한다. 충분히 찾았으면 도구를 더 부르지 말고 '검색 끝'이라고만 쓴다.")
TOOLS = [
    {"name": "search_policy", "description": "치아보험 약관에서 질문과 관련된 조항 원문을 찾는다. 질문은 한 문장으로 독립적으로 쓴다(대명사 금지). "
     "k는 가져올 조항 수(1~5).", "input_schema": {"type": "object", "required": ["query"], "additionalProperties": False,
                                               "properties": {"query": {"type": "string"}, "k": {"type": "integer"}}}},
    {"name": "get_contract", "description": "상담 중인 고객의 계약 정보(가입 시점, 가입 특약, 메모)를 가져온다. 입력은 없다.",
     "input_schema": {"type": "object", "additionalProperties": False, "properties": {}}}]

JUDGE_SYSTEM = """찾은 [문서]가 상담사의 질문에 답하기에 충분한지 0, 1, 2로 판정한다.
- 2: 문서만으로 질문에 답할 수 있다.
- 1: 일부만 답할 수 있다(조건이나 예외가 빠졌거나 질문의 한 부분만 있다).
- 0: 문서에 답할 근거가 없다. 질문이 모호해서 어떤 특약·상황인지 정해지지 않은 경우도 0이다.
reason은 한 문장(60자 이내)으로 쓴다. missing_info에는 부족한 것을 한 줄로 쓴다(2점이면 빈 문자열).
clarifying_question에는 0점일 때만, 상담사가 고객에게 물어볼 한 문장을 쓴다(예: "어떤 특약에 가입하셨나요?"). 아니면 빈 문자열."""
JUDGE_REASON_FIRST = os.environ.get("AGENT_JUDGE_REASON_FIRST", "0") == "1"  # Run 40: 이유를 먼저 쓰고 점수를 정한다(기본 끔)
_judge_props = {"score": {"type": "integer", "enum": [0, 1, 2]}, "reason": {"type": "string"},
                "missing_info": {"type": "string"}, "clarifying_question": {"type": "string"}}
if JUDGE_REASON_FIRST:  # 모델은 스키마의 속성 순서대로 쓰므로 reason이 score보다 앞에 오게 한다
    _judge_props = {"reason": _judge_props["reason"], "score": _judge_props["score"], "missing_info": _judge_props["missing_info"],
                    "clarifying_question": _judge_props["clarifying_question"]}
    JUDGE_SYSTEM += "\n출력 순서: reason(문서가 질문에 답하는지 근거를 먼저 쓴다)을 쓴 다음 그 이유에 맞게 score를 정한다."
JUDGE_SCHEMA = {"type": "object", "required": ["score", "reason", "missing_info", "clarifying_question"], "additionalProperties": False,
                "properties": _judge_props}

ANSWER_EXTRA = """
# 출력 형식 (JSON)
- reasoning: 근거 조항의 지급 조건을 하나씩 질문과 대조한 메모(3문장 이내). 상담사에게 보이지 않는다.
- answer: 규칙에 맞는 상담사용 답변. 근거로 쓴 문장 끝에 [1]처럼 번호를 붙인다.
- answer_status: answered(근거로 답함), partial(일부만 답함), need_info(고객 정보가 있어야 답할 수 있음), out_of_scope(약관 밖).
- citations: 쓴 번호와 그 문서 본문에서 글자 그대로 복사한 quote.
- state_update: 이번 턴까지의 상담 상태. topic은 지금 묻는 주제 한 구절, riders는 대화에서 확인된 특약 이름, facts는 확인된 고객 사실(가입 시점 등)이다.
  이전 상태가 있으면 이어서 갱신한다. 문서에 없는 사실은 넣지 않는다."""
_answer_props = {
    "reasoning": {"type": "string"}, "answer": {"type": "string"},
    "answer_status": {"type": "string", "enum": ["answered", "partial", "need_info", "out_of_scope"]},
    "citations": {"type": "array", "items": {"type": "object", "required": ["number", "quote"], "additionalProperties": False,
                                             "properties": {"number": {"type": "integer"}, "quote": {"type": "string"}}}},
    "state_update": {"type": "object", "required": ["topic", "riders", "facts"], "additionalProperties": False,
                     "properties": {"topic": {"type": "string"}, "riders": {"type": "array", "items": {"type": "string"}},
                                    "facts": {"type": "array", "items": {"type": "string"}}}}}
CITE_FIRST = os.environ.get("AGENT_CITE_FIRST", "0") == "1"  # Run 41: 인용문을 답변보다 먼저 쓴다(기본 끔)
if CITE_FIRST:  # 답변이 방금 복사한 원문 문장을 보며 쓰이도록 citations를 answer 앞에 둔다
    _answer_props = {k: _answer_props[k] for k in ("reasoning", "citations", "answer", "answer_status", "state_update")}
    ANSWER_EXTRA = ANSWER_EXTRA.replace("- answer: 규칙에 맞는 상담사용 답변.", "- answer: citations에 복사한 문장에 담긴 내용만으로 쓴 상담사용 답변(citations에 없는 내용은 쓰지 않는다).")
    ANSWER_EXTRA = ANSWER_EXTRA.replace("- citations: 쓴 번호와 그 문서 본문에서 글자 그대로 복사한 quote.", "- citations: 답에 쓸 근거마다 문서 번호와 그 문서 본문에서 글자 그대로 복사한 quote. answer보다 먼저 쓴다.")
ANSWER_SCHEMA = {"type": "object", "required": ["reasoning", "answer", "answer_status", "citations", "state_update"], "additionalProperties": False,
                 "properties": _answer_props}


def flat(text):
    return "".join(unicodedata.normalize("NFKC", text).split())


def _text(response):
    return next(b.text for b in response.content if b.type == "text").strip()


def _json(response):
    text = next((b.text for b in response.content if b.type == "text"), "").strip()
    if "{" not in text or "}" not in text:  # 원인을 알 수 있게 종료 사유와 블록 종류를 오류에 담는다(응답 내용은 담지 않는다)
        raise RuntimeError(f"JSON 없음: stop_reason={response.stop_reason}, blocks={[b.type for b in response.content]}, 글자수={len(text)}")
    return json.loads(text[text.index("{"):text.rindex("}") + 1])


class Turn:
    """한 턴의 호출 기록: 단계별 시간 없이 호출 수와 토큰만 센다."""

    def __init__(self, client, model):
        self.client, self.model = client, model
        self.usage = {"calls": 0, "input": 0, "output": 0, "cache_read": 0, "cache_write": 0}
        self.trace = []

    def call(self, **kwargs):
        response = self.client.messages.create(model=self.model, thinking={"type": "disabled"}, **kwargs)
        u = response.usage
        self.usage["calls"] += 1
        self.usage["input"] += u.input_tokens
        self.usage["output"] += u.output_tokens
        self.usage["cache_read"] += getattr(u, "cache_read_input_tokens", 0) or 0
        self.usage["cache_write"] += getattr(u, "cache_creation_input_tokens", 0) or 0
        return response

    def structured(self, system, user, schema, max_tokens, cache_system=False, label=None):
        block = [{"type": "text", "text": system, **({"cache_control": {"type": "ephemeral"}} if cache_system else {})}]
        start = time.perf_counter()
        before = self.usage["output"]
        response = self.call(max_tokens=max_tokens, system=block, messages=[{"role": "user", "content": user}],
                             output_config={"format": {"type": "json_schema", "schema": schema}})
        if label:  # 단계별 API 응답 시간과 출력 토큰(Run 41)
            self.usage[label + "_sec"] = round(time.perf_counter() - start, 2)
            self.usage[label + "_out"] = self.usage["output"] - before
        return _json(response)


def state_text(state):
    if not state or not (state.get("topic") or state.get("riders") or state.get("facts")):
        return ""
    lines = [f"주제: {state.get('topic', '')}"]
    if state.get("riders"):
        lines.append("대화에서 확인된 특약: " + ", ".join(state["riders"]))
    if state.get("facts"):
        lines.append("확인된 고객 사실: " + "; ".join(state["facts"]))
    return "[상담 상태]\n" + "\n".join(lines)


def contract_text(contract):
    parts = []
    if contract.get("join_date"):
        parts.append(f"가입 시점: {contract['join_date']}")
    if contract.get("riders"):
        parts.append(f"가입 특약: {contract['riders']}")
    if contract.get("note"):
        parts.append(f"메모: {contract['note']}")
    return "\n".join(parts)


def search_with_tools(turn, query, contract, retrieve):
    """모델이 search_policy / get_contract를 부르게 하고 앱이 실행한다. 찾은 조항을 번호를 붙여 모아 돌려준다."""
    sources, searches, messages = [], 0, [{"role": "user", "content": f"[검색용 질문]\n{query}"}]
    seen = set()

    def add(windows):
        lines = []
        for w in windows:
            key = (w["rider"], w["page"], w["text"][:60])
            if key not in seen and len(sources) < MAX_SOURCES:
                seen.add(key)
                sources.append({"number": len(sources) + 1, "rider": w["rider"], "page": w["page"], "text": w["text"]})
            else:
                continue
            lines.append(f"[{sources[-1]['number']}] {w['rider']} p.{w['page']}\n{w['text']}")
        return "\n\n".join(lines) or "새로 찾은 조항이 없습니다."

    for step in range(MAX_SEARCHES + 2):
        response = turn.call(max_tokens=600, system=TOOL_SYSTEM, tools=TOOLS, messages=messages,
                             tool_choice={"type": "any"} if step == 0 else {"type": "auto"})
        messages.append({"role": "assistant", "content": response.content})
        uses = [b for b in response.content if b.type == "tool_use"]
        if not uses:
            break
        results = []
        for use in uses:
            if use.name == "search_policy":
                if searches >= MAX_SEARCHES:
                    out = "검색 횟수 상한에 도달했습니다. 지금까지 찾은 조항으로 마칩니다."
                else:
                    searches += 1
                    q = str(use.input.get("query") or query)[:300]
                    k = max(1, min(int(use.input.get("k") or 5), 5))
                    out = add(retrieve(q, k))
                    turn.trace.append({"tool": "search_policy", "query": q, "k": k})
            elif use.name == "get_contract":
                out = contract_text(contract) or "등록된 계약 정보가 없습니다."
                turn.trace.append({"tool": "get_contract"})
            else:
                out = "알 수 없는 도구입니다."
            results.append({"type": "tool_result", "tool_use_id": use.id, "content": out})
        messages.append({"role": "user", "content": results})
    if not sources:  # 모델이 검색하지 않았다. 숨기지 않고 기록한 뒤 재작성한 질문으로 직접 검색한다.
        turn.trace.append({"tool": "search_policy", "query": query, "k": 5, "note": "모델이 호출하지 않아 앱이 직접 실행"})
        add(retrieve(query, 5))
    return sources


def run(client, model, question, query, history, state, contract, retrieve):
    turn = Turn(client, model)
    history_block = prompts.history_text(history) if history else "(없음)"
    # 3 의도 분류
    intent = turn.structured(INTENT_SYSTEM, f"[대화 기록]\n{history_block}\n\n[상담사의 질문]\n{question}", INTENT_SCHEMA, 120)
    base = {"query": query, "intent": intent["intent"], "intent_label": INTENT_LABEL[intent["intent"]],
            "needs_contract_info": intent["needs_contract_info"], "state": state or {}, "trace": turn.trace, "usage": turn.usage}
    out_of_scope_reply = {"answer": "치아보험 약관과 관계없는 질문이라 답변하지 않습니다. 약관에 대한 질문으로 바꿔 주세요.", "citations": [],
                          "abstained": True, "answer_status": "out_of_scope"}
    soft = intent["intent"] == "out_of_scope" and SOFT_BLOCK
    if intent["intent"] == "out_of_scope" and not SOFT_BLOCK:
        return {**base, **out_of_scope_reply, "sources": [], "evidence_score": None}
    # SOFT_BLOCK(Run 39): 분류만으로 막지 않고 검색·근거 판정을 거친 뒤, 근거가 0점일 때만 약관 밖으로 거절한다.
    # 4 약관 검색(Function calling)
    sources = search_with_tools(turn, query, contract, retrieve)
    docs = "\n\n".join(f"[{s['number']}] {s['rider']} p.{s['page']}\n<문서>\n{s['text']}\n</문서>" for s in sources)
    # 5 근거 판정
    judge = turn.structured(JUDGE_SYSTEM, f"[문서]\n{docs}\n\n[상담사의 질문]\n{query}", JUDGE_SCHEMA, 800, label="judge")
    base.update(evidence_score=judge["score"], evidence_reason=judge["reason"], missing_info=judge["missing_info"], sources=sources)
    if soft and judge["score"] == 0:
        return {**base, **out_of_scope_reply}
    if judge["score"] == 0:
        ask = judge["clarifying_question"] or "질문을 더 구체적으로 알려 주세요."
        return {**base, "answer": f"찾은 약관만으로는 답하기 어렵습니다. 먼저 확인해 주세요: {ask}", "citations": [], "abstained": False,
                "answer_status": "need_info"}
    # 6·7 답변 생성 + 구조화 출력
    blocks = [f"[오늘 날짜] {datetime.date.today().isoformat()}", state_text(state), "[고객 계약 정보]\n" + contract_text(contract) if contract_text(contract) else "",
              prompts.answer_prompt(question, query, history, sources, with_boundaries=True)]
    if judge["score"] == 1:
        blocks.append("[근거 판정] 일부만 답할 수 있다: " + judge["missing_info"] + "\n답할 수 있는 부분만 쓰고 나머지는 \"문서에서 확인되지 않습니다\"라고 쓴다.")
    out = turn.structured(prompts.RULES + ANSWER_EXTRA, "\n\n".join(b for b in blocks if b), ANSWER_SCHEMA, 1500, cache_system=True, label="answer")
    citations = []
    for item in out["citations"]:
        n = item["number"]
        src = sources[n - 1] if 1 <= n <= len(sources) else None
        citations.append({"number": n, "page": src and src["page"], "rider": src and src["rider"], "quote": item["quote"],
                          "quote_ok": bool(src) and bool(flat(item["quote"])) and flat(item["quote"]) in flat(src["text"])})
    answer = out["answer"]
    return {**base, "answer": answer, "citations": citations, "answer_status": out["answer_status"],
            "abstained": answer.strip().startswith(prompts.REFUSAL.rstrip(".")) and not citations, "state": out["state_update"],
            "reasoning": out["reasoning"]}
