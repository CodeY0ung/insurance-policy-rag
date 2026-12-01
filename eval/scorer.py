"""자체 채점기: 대회 사이트 '채점 방식' 안내(2026-11-30 확인)를 따른 근사 구현.

절차: NFKC 정규화 -> 공백·문장부호 제거 -> 글자 2-gram ->
      정답 근거 2-gram 중 passage에 든 비율(중복 개수 반영) >= 0.7 이면 hit.
      passage는 하나씩, 앞의 500자까지만, 질문당 앞의 5개까지만 본다.

근사인 부분:
  - 어떤 문자를 '문장부호'로 보는지는 안내에 없다. 여기서는 유니코드 분류 P(문장부호)만 지운다.
    '|', '<', '>' 같은 기호(분류 S)는 남긴다.
  - 500자를 자르는 시점(정규화 전)과 중복 개수 계산법은 안내를 해석한 것이다.
  - 특약 구분은 대회가 어떻게 하는지 알 수 없다. 여기서는 평가 문항의 정답 특약과
    passage에 붙인 특약 메타데이터가 같은지 본다.
"""
import unicodedata
from collections import Counter

MAX_CONTEXTS, MAX_CHARS = 5, 500


def normalize(text):
    text = unicodedata.normalize("NFKC", text)
    return "".join(c for c in text if not c.isspace() and not unicodedata.category(c).startswith("P"))


def bigrams(text):
    text = normalize(text)
    return Counter(text[i:i + 2] for i in range(len(text) - 1))


def overlap(gold, passage):
    """(일치한 2-gram 수, 정답 근거의 2-gram 수)"""
    wanted = bigrams(gold)
    return sum((wanted & bigrams(passage)).values()), sum(wanted.values())


def coverage(gold, passage):
    matched, total = overlap(gold, passage)
    return matched / total if total else 0.0


def is_hit(gold, passage):
    matched, total = overlap(gold, passage[:MAX_CHARS])
    return total > 0 and matched * 10 >= total * 7  # 정확히 70%인 경우를 실수 오차 없이 판정


def first_hit_rank(item, contexts):
    """item: {"evidences": [{"text": ..., "rider": ...}], "rider_specified": bool}
    contexts: 순위 순서의 [{"text": ..., "rider": ...}] 또는 문자열.
    evidences가 여러 개면 어느 하나만 맞아도 정답이다 (같은 문구가 여러 곳에 있는 경우)."""
    for rank, context in enumerate(contexts[:MAX_CONTEXTS], 1):
        if isinstance(context, str):
            context = {"text": context}
        for evidence in item["evidences"]:
            if item.get("rider_specified") and "rider" in context and context["rider"] != evidence["rider"]:
                continue
            if is_hit(evidence["text"], context["text"]):
                return rank
    return None


def summarize(ranks):
    ranks = list(ranks)
    n = len(ranks)
    if not n:
        raise ValueError("채점할 문항이 없습니다.")
    return {"n": n,
            "mrr@5": sum(1 / r for r in ranks if r) / n,
            "hit@1": sum(r == 1 for r in ranks) / n,
            "hit@5": sum(r is not None for r in ranks) / n}


def evaluate(items, results):
    """items: 평가 문항 목록(각각 id 포함), results: {id: contexts}. 결과가 없는 문항은 0점."""
    ranks = {item["id"]: first_hit_rank(item, results.get(item["id"], [])) for item in items}
    report = {"all": summarize(ranks.values()), "ranks": ranks}
    for name, flag in (("rider_specified", True), ("rider_unspecified", False)):
        group = [ranks[i["id"]] for i in items if bool(i.get("rider_specified")) is flag]
        if group:
            report[name] = summarize(group)
    return report
