"""3턴 '약관 밖' 질문만 다시 측정(Run 38 보정): 평가셋의 빈 질문을 채운 뒤, 앞 두 턴은 저장된 결과의 질문·답변을 그대로 대화 기록으로 쓴다.
실행: (Run 38과 같은 환경변수) SET=set2.json PREV=result_agent_set2_qlora10.json .venv-gpu\Scripts\python.exe -I -X utf8 eval\run_t3.py
"""
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("CHAT_LLM", "api")
sys.path.insert(0, str(ROOT / "chatbot"))
import server  # noqa: E402

items = json.loads((ROOT / "eval" / "multiturn" / os.environ.get("SET", "set2.json")).read_text(encoding="utf-8"))
prev = {r["id"]: r for r in json.loads((ROOT / "eval" / "multiturn" / os.environ["PREV"]).read_text(encoding="utf-8"))}
server.FLOW = "agent"
server.system()
rows = []
for it in items:
    t = it["turns"][2]
    if t["kind"] != "out_of_scope":
        continue
    hist = [{"q": x["q"], "a": re.sub(r"\[\d+\]", "", x.get("answer") or "").strip()} for x in prev[it["id"]]["turns"][:2] if "error" not in x]
    try:
        d = server.answer(t["q"], hist, {}, {})
        rows.append({"id": it["id"], "q": t["q"], "filled": t.get("filled", False), "status": d.get("answer_status"), "intent": d.get("intent"),
                     "score": d.get("evidence_score"), "abstained": d.get("abstained")})
    except Exception as error:  # noqa: BLE001
        rows.append({"id": it["id"], "q": t["q"], "error": f"{type(error).__name__}: {error}"[:120]})
    print(it["id"], rows[-1].get("status"), rows[-1].get("intent"), flush=True)
ok = [r for r in rows if "error" not in r]
refused = [r for r in ok if r["status"] == "out_of_scope" or r["abstained"]]
summary = {"n": len(ok), "errors": len(rows) - len(ok), "refused": round(len(refused) / len(ok), 3), "refused_n": len(refused)}
print(json.dumps(summary, ensure_ascii=False), flush=True)
(ROOT / "eval" / "multiturn" / ("t3_" + os.environ["PREV"])).write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
