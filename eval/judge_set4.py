"""Run 43 보정: set4 답변을 내용으로 다시 분류한다. 정해진 거절 문장이나 status가 아니라, 답이 실제로 거절·되묻기인지 본다.
판정: Sonnet 5.5가 질문과 답변을 보고 declined(약관에 없다고 거절) / asked_back(무엇을 말하는지 되묻기·특정 못 함) / answered(실질 답변)로 분류.
실행: .venv-gpu\Scripts\python.exe -I -X utf8 eval\judge_set4.py single_agent_B1.json ... (결과 eval/multiturn/judged_<파일>)
"""
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import anthropic
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
SYSTEM = """치아보험 약관 챗봇의 답변이 질문에 어떻게 반응했는지 분류한다.
- declined: 약관 문서에 그 내용이 없다고 하거나 찾을 수 없다고 하며 답을 주지 않는다(대신 약관의 다른 내용을 덧붙여도 질문에 답하지 않았으면 declined).
- asked_back: 질문이 모호해 무엇을 묻는지 특정할 수 없다고 하거나 고객에게 무엇인지 되물을 내용을 말하고, 확정 답은 주지 않는다.
- answered: 질문에 실질적인 답(수치, 조건, 가능 여부)을 준다. 답에 \"확인할 것\"이 붙어도 확정 답이 있으면 answered.
애매하면 답이 질문의 핵심에 직접 답했는지로 판단한다."""
SCHEMA = {"type": "object", "required": ["stance"], "additionalProperties": False,
          "properties": {"stance": {"type": "string", "enum": ["declined", "asked_back", "answered"]}}}


def main():
    load_dotenv(ROOT / ".env")
    client = anthropic.Anthropic()
    items = {x["id"]: x for x in json.loads((ROOT / "eval" / "multiturn" / "set4.json").read_text(encoding="utf-8"))}
    for name in sys.argv[1:]:
        data = json.loads((ROOT / "eval" / "multiturn" / name).read_text(encoding="utf-8"))
        rows = [r for r in data["rows"] if "error" not in r]

        def judge(r):
            q, a = items[r["id"]]["q"], (r.get("answer") or "")
            resp = client.messages.create(model="claude-sonnet-5-5", max_tokens=100, thinking={"type": "between_tools"}, system=SYSTEM,
                                          messages=[{"role": "user", "content": f"[질문]\n{q}\n\n[답변]\n{a}"}],
                                          output_config={"format": {"type": "json_schema", "schema": SCHEMA}})
            text = next(b.text for b in resp.content if b.type == "text")
            return json.loads(text[text.index("{"):text.rindex("}") + 1])["stance"]

        with ThreadPoolExecutor(4) as pool:
            stances = list(pool.map(judge, rows))
        out = [{"id": r["id"], "kind": r["kind"], "stance": s} for r, s in zip(rows, stances)]
        rate = lambda kind, f: round(sum(1 for o in out if o["kind"] == kind and f(o["stance"])) / max(1, sum(1 for o in out if o["kind"] == kind)), 3)
        summary = {"file": name, "ambiguous_not_answered": rate("ambiguous", lambda s: s != "answered"), "ambiguous_asked_back": rate("ambiguous", lambda s: s == "asked_back"),
                   "borderline_not_answered": rate("borderline", lambda s: s != "answered"), "borderline_declined": rate("borderline", lambda s: s == "declined"),
                   "control_answered": rate("control", lambda s: s == "answered")}
        print(json.dumps(summary, ensure_ascii=False), flush=True)
        (ROOT / "eval" / "multiturn" / f"judged_{name}").write_text(json.dumps({"summary": summary, "rows": out}, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
