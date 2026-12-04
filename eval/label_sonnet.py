"""Run 27: 후보 20개를 보고 Sonnet이 '답이 들어 있는 후보'를 모두 표시한다(정답 표시).
  .venv-gpu\Scripts\python.exe -I -X utf8 eval\label_sonnet.py [문항 수 500]
입력: eval/train2/set.json, eval/runs/llm_candidates_top20_train2.json. 결과: eval/train2/labels.json, 캐시 eval/train2/sonnet_cache.json
키는 .env의 ANTHROPIC_API_KEY, 출력하지 않는다. 대회 질문은 쓰지 않는다.
"""
import hashlib
import json
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

EVAL = Path(__file__).resolve().parent
ROOT = EVAL.parent
sys.path.insert(0, str(EVAL))
import scorer  # noqa: E402

MODEL = "claude-sonnet-5-5"
OUT = EVAL / "train2"
SCHEMA = {"type": "object", "properties": {"answers": {"type": "array", "items": {"type": "integer"}}},
          "required": ["answers"], "additionalProperties": False}
SYSTEM = ("너는 보험 약관 검색 결과를 채점한다. 고객 질문과 번호가 붙은 약관 후보가 주어진다. "
          "후보 하나만 읽고도 질문에 답할 수 있는(답의 핵심 근거 문장이 들어 있는) 후보의 번호를 모두 answers에 넣는다. "
          "질문에 특약 이름이 있으면 그 특약의 후보만 인정한다. 주제만 비슷하고 답이 없는 후보는 넣지 않는다. 답이 되는 후보가 없으면 빈 배열.")
_lock = threading.Lock()
USAGE = {"input": 0, "output": 0, "calls": 0}
_client = None


def ask(prompt):
    global _client
    import anthropic
    from dotenv import load_dotenv
    if _client is None:
        load_dotenv(ROOT / ".env")
        _client = anthropic.Anthropic()
    common = dict(model=MODEL, max_tokens=300, thinking={"type": "between_tools"}, system=SYSTEM,
                  messages=[{"role": "user", "content": prompt}],
                  output_config={"format": {"type": "json_schema", "schema": SCHEMA}})
    r = _client.messages.create(**common)  # 400이면 그대로 실패시킨다(스키마 없이 몰래 재시도하지 않음)
    with _lock:
        USAGE["input"] += r.usage.input_tokens; USAGE["output"] += r.usage.output_tokens; USAGE["calls"] += 1
    text = next(b.text for b in r.content if b.type == "text")
    return json.loads(text[text.index("{"):text.rindex("}") + 1])


def main(total="500"):
    total = int(total)
    items = {i["id"]: i for i in json.loads((OUT / "set.json").read_text(encoding="utf-8"))}
    rows = json.loads((EVAL / "runs" / "llm_candidates_top20_train2.json").read_text(encoding="utf-8"))["train2"]
    rows = [r for r in rows if r["id"] in items]
    rows.sort(key=lambda r: (items[r["id"]]["split"] != "val", r["id"]))  # 검증 문항 먼저
    rows = rows[:total]
    cache_path = OUT / "sonnet_cache.json"
    cache = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {}

    def work(row):
        cands = row["candidates"]
        body = "\n\n".join(f"[{n}] {c['rider']} p.{c['page']}\n{c.get('shown', c['text'])}" for n, c in enumerate(cands, 1))
        prompt = f"질문: {row['question']}\n\n후보:\n{body}"
        key = hashlib.sha1(f"{MODEL}\x00{SYSTEM}\x00{prompt}".encode("utf-8")).hexdigest()
        if key in cache:
            return cache[key]
        for _ in range(2):
            try:
                result = ask(prompt)
                with _lock:
                    cache[key] = result
                return result
            except Exception as error:  # noqa: BLE001
                last = str(error)[:100]
        return {"error": last}

    labels, agree = {}, [0, 0, 0]
    with ThreadPoolExecutor(8) as pool:
        for done, (row, result) in enumerate(zip(rows, pool.map(work, rows)), 1):
            item = items[row["id"]]
            construct = [n for n, c in enumerate(row["candidates"], 1)
                         if any(scorer.is_hit(e["text"], c["text"]) and (not item.get("rider_specified") or c["rider"] == e["rider"])
                                for e in item["evidences"])]
            sonnet = [n for n in result.get("answers", []) if 1 <= n <= len(row["candidates"])] if "error" not in result else None
            labels[row["id"]] = {"construct": construct, "sonnet": sonnet}
            if sonnet is not None:
                agree[0] += set(construct) == set(sonnet); agree[1] += bool(set(sonnet) - set(construct)); agree[2] += bool(set(construct) - set(sonnet))
            if done % 50 == 0:
                cache_path.write_text(json.dumps(cache), encoding="utf-8")
                print(f"  {done}/{len(rows)} 입력 {USAGE['input']} 출력 {USAGE['output']} 토큰 호출 {USAGE['calls']}", flush=True)
    cache_path.write_text(json.dumps(cache), encoding="utf-8")
    (OUT / "labels.json").write_text(json.dumps(labels, ensure_ascii=False), encoding="utf-8")
    n = len(labels)
    print(f"문항 {n}: 구성상 정답과 Sonnet 표시가 같음 {agree[0]}, Sonnet이 더 표시 {agree[1]}, 구성상 정답을 Sonnet이 안 고름 {agree[2]}")
    print(f"API 호출 {USAGE['calls']}회, 입력 {USAGE['input']} 출력 {USAGE['output']} 토큰", flush=True)


if __name__ == "__main__":
    main(*sys.argv[1:])
