"""Run 27: 대회 통계(해요체 99%, 특약명 22%, 숫자 12%, 글자 수 중앙 52)에 맞춘 학습용 질문 생성.
(Run 26 build_train.py의 변형, 결과 eval/train2/set.json) 원래 설명:
순위 모델 학습용 질문 생성. 약관 원문(트리 검색 단위)에서 claude-haiku-5-5가 질문과 정답 근거를 만든다.

  .venv-gpu\\Scripts\\python.exe -I -X utf8 eval\\build_train.py [질문 수 1400]
결과: eval/train/set.json (같은 형식: id, question, evidences, rider, rider_specified, page, style, split)
- 대회 질문은 읽지 않는다. 개발용·v3·v4의 정답 근거와 겹치는 단위(근거 2-gram이 단위에 70% 이상, 평가 문항의 적중 기준과 같음)는 뽑지 않는다.
- 정답 근거는 단위 원문에서 그대로 인용해야 하고(채점기 coverage 0.9 이상), 질문이 근거를 베끼면(2-gram 겹침 0.6 이상) 버린다.
- 키는 .env의 ANTHROPIC_API_KEY, 출력하지 않는다. 응답은 eval/train/gen_cache.json에 저장해 이어하기.
"""
import hashlib
import json
import random
import sys
import threading
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

EVAL = Path(__file__).resolve().parent
ROOT = EVAL.parent
sys.path.insert(0, str(EVAL))
sys.path.insert(0, str(ROOT / "contest"))
import build_eval  # noqa: E402
import scorer  # noqa: E402
import tree  # noqa: E402

MODEL = "claude-haiku-5-5"
SEED = 20261207
OUT = EVAL / "train2"
EVAL_SETS = [EVAL / "v2" / "dev.json", EVAL / "v3" / "image_tune.json", EVAL / "v4" / "set.json"]
STYLES = [("해요체", 1.0)]
LENGTHS = [40, 44, 48, 50, 52, 54, 56, 60, 64, 70]
RIDER_SHARE = 0.16  # 특약 단위 중 약 32%에서 이름 지정(전체 약 22%)

SCHEMA = {"type": "object", "properties": {"question": {"type": "string"}, "evidence": {"type": "string"}},
          "required": ["question", "evidence"], "additionalProperties": False}
SYSTEM = (
    "너는 보험 약관 검색 시험의 문제를 만든다. 주어진 약관 원문만 보고, 일반 고객이 상담 창구에 실제로 물을 법한 질문 1개를 쓴다.\n"
    "규칙:\n"
    "- 질문의 답이 주어진 원문 안에 들어 있어야 한다. 원문에 없는 내용을 묻지 않는다.\n"
    "- 원문의 문장이나 용어를 그대로 베끼지 말고, 고객이 쓰는 일상어로 바꿔 묻는다 (예: '해지'를 '그만두면', '피보험자'를 '내가').\n"
    "- 지정한 말투(해요체: 문장을 '~요?'로 끝낸다)와 글자 수(±8자)를 지킨다. 질문 하나만 쓴다. 인사나 설명을 붙이지 않는다.\n"
    "- evidence에는 답이 들어 있는 원문 문장을 한 글자도 고치지 말고 그대로 옮긴다(줄바꿈은 공백으로 바꿔도 된다). 1~3문장, 최대 300자.\n"
    "- 특약 이름이 지정되면 질문 안에 그 특약 이름(또는 줄임말)을 자연스럽게 넣는다."
)

_client = None
_lock = threading.Lock()
USAGE = {"input": 0, "output": 0, "calls": 0}


def ask(prompt):
    global _client
    import anthropic
    from dotenv import load_dotenv
    if _client is None:
        load_dotenv(ROOT / ".env")
        _client = anthropic.Anthropic()
    common = dict(model=MODEL, max_tokens=1500, thinking={"type": "disabled"}, system=SYSTEM, messages=[{"role": "user", "content": prompt}],
                  output_config={"format": {"type": "json_schema", "schema": SCHEMA}})
    try:
        response = _client.messages.create(**common)
    except anthropic.BadRequestError:
        common.pop("output_config"); common.pop("thinking", None)
        response = _client.messages.create(**common)
    with _lock:
        USAGE["input"] += response.usage.input_tokens
        USAGE["output"] += response.usage.output_tokens
        USAGE["calls"] += 1
    text = next(b.text for b in response.content if b.type == "text")
    return json.loads(text[text.index("{"):text.rindex("}") + 1])


def eval_evidence():
    texts = []
    for path in EVAL_SETS:
        for item in json.loads(path.read_text(encoding="utf-8")):
            texts += [e["text"] for e in item["evidences"]]
    return texts


def pick_units(total, rng):
    banned = eval_evidence()
    banned_grams = [scorer.bigrams(t) for t in banned]
    pool = []
    for unit in tree.units(True):
        body = unit["body"]
        if len(scorer.normalize(body)) < 60 or unit["kind"] == "title":
            continue
        grams = scorer.bigrams(body)
        if any(sum((g & grams).values()) >= 0.7 * max(1, sum(g.values())) for g in banned_grams):  # 평가 문항의 적중 기준과 같다
            continue
        pool.append(unit)
    print(f"학습에 쓸 수 있는 단위 {len(pool)}개 (평가 정답 근거와 겹치는 단위는 제외)", flush=True)
    rng.shuffle(pool)
    picks = pool + pool + pool  # 단위당 최대 3문항(글자 수가 다름)
    return picks[:total], len(pool)


def main(total="1150"):
    total = int(total)
    rng = random.Random(SEED)
    OUT.mkdir(exist_ok=True)
    cache_path = OUT / "gen_cache.json"
    cache = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {}
    units, pool_size = pick_units(total, rng)
    jobs = []
    for n, unit in enumerate(units):
        r = random.Random(f"{SEED}-{n}")
        style = r.choices([s for s, _ in STYLES], [w for _, w in STYLES])[0]
        length = r.choice(LENGTHS)
        named = unit["rider"] != "주계약" and r.random() < RIDER_SHARE / 0.5  # 특약 단위에서만 이름 지정
        digit = any(c.isdigit() for c in unit["body"]) and r.random() < 0.2  # 전체 약 12%
        jobs.append({"n": n, "unit": unit, "style": style, "length": length, "named": named, "digit": digit})

    def work(job):
        unit = job["unit"]
        short = build_eval.short_name(unit["rider"])
        prompt = (f"[약관 원문]\n계약: {short}\n{unit['body']}\n\n"
                  f"말투: {job['style']} / 글자 수: 약 {job['length']}자 / "
                  f"{'특약 이름을 질문에 넣을 것: ' + short if job['named'] else '특약 이름은 넣지 않아도 된다'}"
                  f"{' / 질문에 원문에 나온 숫자(기간·횟수·금액·나이 등)를 넣을 것' if job['digit'] else ''}")
        key = hashlib.sha1(f"{MODEL}\x00{SYSTEM}\x00{prompt}".encode("utf-8")).hexdigest()
        if key in cache:
            return key, cache[key]
        for _ in range(2):
            try:
                result = ask(prompt)
                with _lock:
                    cache[key] = result
                return key, result
            except Exception as error:  # noqa: BLE001
                last = str(error)[:120]
        return key, {"error": last}

    results = []
    with ThreadPoolExecutor(8) as pool:
        for done, (job, (key, result)) in enumerate(zip(jobs, pool.map(work, jobs)), 1):
            results.append((job, result))
            if done % 100 == 0:
                cache_path.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
                print(f"  {done}/{len(jobs)} 호출 {USAGE['calls']}회 입력 {USAGE['input']} 출력 {USAGE['output']} 토큰", flush=True)
    cache_path.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")

    contest = json.loads((ROOT / "contest" / "submission_template.json").read_text(encoding="utf-8"))["results"]
    contest_grams = [scorer.bigrams(c["question"]) for c in contest]  # 코드로만 비교, 출력하지 않는다
    items, rejects = [], Counter()
    seen_questions = set()
    for job, result in results:
        unit = job["unit"]
        q, ev = (result.get("question") or "").strip(), " ".join((result.get("evidence") or "").split())
        if not q or not ev:
            rejects["응답 없음"] += 1
            continue
        if not 20 <= len(q) <= 95:
            rejects["질문 길이"] += 1
            continue
        if scorer.coverage(ev, unit["body"]) < 0.9:
            rejects["근거가 원문에 없음"] += 1
            continue
        if sum((scorer.bigrams(q) & scorer.bigrams(ev)).values()) / max(1, sum(scorer.bigrams(q).values())) >= 0.6:
            rejects["질문이 근거를 베낌"] += 1
            continue
        qg = scorer.bigrams(q)
        if any(sum((qg & g).values()) / max(1, sum(qg.values())) >= 0.6 for g in contest_grams):
            rejects["대회 질문과 비슷함"] += 1
            continue
        if not q.rstrip().endswith("?") or not q.rstrip("? ").endswith("요"):
            rejects["해요체 물음표 아님"] += 1
            continue
        if job["digit"] and not any(ch.isdigit() for ch in q):
            rejects["숫자 누락"] += 1
            continue
        short = build_eval.short_name(unit["rider"])
        if job["named"] and short not in q:
            rejects["특약 이름 누락"] += 1
            continue
        if q in seen_questions:
            rejects["중복 질문"] += 1
            continue
        seen_questions.add(q)
        items.append({"id": f"t{len(items) + 1:04d}", "question": q, "evidence": ev,
                      "evidences": [{"text": ev, "rider": unit["rider"], "page": unit["page"]}],
                      "rider": unit["rider"], "rider_specified": bool(job["named"]), "page": unit["page"],
                      "style": job["style"], "unit_kind": unit["kind"], "digit": bool(job["digit"])})
    rng2 = random.Random(SEED + 1)
    order = list(range(len(items)))
    rng2.shuffle(order)
    for rank, i in enumerate(order):
        items[i]["split"] = "val" if rank < 100 else "train"
    (OUT / "set.json").write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"생성 {len(items)}개(검증 {sum(i['split'] == 'val' for i in items)}), 버림 {dict(rejects)}, "
          f"스타일 {dict(Counter(i['style'] for i in items))}, 특약 지정 {sum(i['rider_specified'] for i in items)}", flush=True)
    print(f"API 호출 {USAGE['calls']}회, 입력 {USAGE['input']} 출력 {USAGE['output']} 토큰", flush=True)


if __name__ == "__main__":
    main(*sys.argv[1:])
