"""답변의 근거 충실도 판정(Run 41). 답변이 화면에 보여 준 근거 글만으로 뒷받침되는지 Sonnet이 문장별로 판정한다.
입력: eval/multiturn/result_*.json (sources와 answer가 저장된 결과). 상태가 answered/partial인 1·2턴만 본다.
실행: .venv-gpu\Scripts\python.exe -I -X utf8 eval\faithfulness.py result_agent_set3_B2.json result_agent_set3_D.json
결과: eval/multiturn/faith_<파일>.json 과 표준 출력 요약. 판정 모델이 답변 모델(Haiku)과 달라 자기 편향을 줄인다.
"""
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import anthropic
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
JUDGE = "claude-sonnet-5-5"
SYSTEM = """상담사용 챗봇의 답변이 제공된 [근거 글]만으로 뒷받침되는지 문장별로 판정한다.
- 답변을 의미 단위 주장(claims)으로 나눈다. "확인할 것:"으로 시작하는 줄(고객에게 물어볼 질문)과 "문서에서 확인되지 않습니다" 같은 한계 고지는 주장에서 뺀다. [1] 같은 번호는 무시한다.
- 각 주장이 근거 글에 있는 내용으로 확인되면 supported, 근거 글에 없는 예시·조건·숫자·기간·결론이 덧붙었거나 근거와 다르면 unsupported다.
- 약관 상식이나 일반 지식으로 맞더라도 근거 글에 없으면 unsupported다.
- unsupported 주장은 그 문구를 짧게 옮겨 적는다(unsupported_claims)."""
SCHEMA = {"type": "object", "required": ["n_claims", "n_unsupported", "unsupported_claims"], "additionalProperties": False,
          "properties": {"n_claims": {"type": "integer"}, "n_unsupported": {"type": "integer"},
                         "unsupported_claims": {"type": "array", "items": {"type": "string"}}}}


def judge(client, turn):
    docs = "\n\n".join(f"[{s['number']}] {s['rider']} p.{s['page']}\n{s['text']}" for s in turn["sources"])
    answer = re.sub(r"\[\d+\]", "", turn["answer"] or "")
    response = client.messages.create(model=JUDGE, max_tokens=1500, thinking={"type": "between_tools"}, system=SYSTEM,
                                      messages=[{"role": "user", "content": f"[근거 글]\n{docs}\n\n[답변]\n{answer}"}],
                                      output_config={"format": {"type": "json_schema", "schema": SCHEMA}})
    text = next(b.text for b in response.content if b.type == "text")
    return json.loads(text[text.index("{"):text.rindex("}") + 1])


def main():
    load_dotenv(ROOT / ".env")
    client = anthropic.Anthropic()
    for name in sys.argv[1:]:
        data = json.loads((ROOT / "eval" / "multiturn" / name).read_text(encoding="utf-8"))
        jobs = [(d["id"], i, t) for d in data for i, t in enumerate(d["turns"][:2])
                if "error" not in t and t.get("status") in ("answered", "partial") and t.get("sources")]
        with ThreadPoolExecutor(4) as pool:
            results = list(pool.map(lambda j: judge(client, j[2]), jobs))  # 오류는 숨기지 않고 그대로 낸다
        rows = [{"id": j[0], "turn": j[1], **r, "answer": j[2]["answer"]} for j, r in zip(jobs, results)]
        n_claims, n_bad = sum(r["n_claims"] for r in results), sum(r["n_unsupported"] for r in results)
        summary = {"file": name, "judge": JUDGE, "answers": len(rows), "answers_with_unsupported": sum(1 for r in results if r["n_unsupported"] > 0),
                   "rate_answers": round(sum(1 for r in results if r["n_unsupported"] > 0) / len(rows), 3),
                   "claims": n_claims, "unsupported_claims": n_bad, "rate_claims": round(n_bad / n_claims, 3) if n_claims else None}
        print(json.dumps(summary, ensure_ascii=False), flush=True)
        (ROOT / "eval" / "multiturn" / f"faith_{name}").write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
