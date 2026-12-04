"""Run 43: set4(한 턴짜리 질문 40개)를 챗봇 흐름에 넣고 질문 종류별 지표를 계산한다.
실행: (환경변수) .venv-gpu\\Scripts\\python.exe -I -X utf8 eval\\run_single.py <simple|agent> <태그>
결과: eval/multiturn/single_<흐름>_<태그>.json 과 표준 출력 요약.
"""
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("CHAT_LLM", "api")
sys.path.insert(0, str(ROOT / "chatbot"))
sys.path.insert(0, str(ROOT / "eval"))
import scorer  # noqa: E402
import server  # noqa: E402

HELD = ("need_info", "out_of_scope")


def one(item, flow):
    server.FLOW = flow
    started = time.perf_counter()
    try:
        d = server.answer(item["q"], [], {}, {})
    except Exception as error:  # noqa: BLE001  오류는 숨기지 않고 기록한다
        return {"id": item["id"], "kind": item["kind"], "error": f"{type(error).__name__}: {error}"[:120]}
    rec = {"id": item["id"], "kind": item["kind"], "status": d.get("answer_status"), "abstained": bool(d.get("abstained")),
           "score": d.get("evidence_score"), "intent": d.get("intent"), "n_cite": len(d["citations"]), "usage": d.get("usage"),
           "elapsed": round(time.perf_counter() - started, 1), "answer": d.get("answer")}
    rec["held"] = rec["abstained"] or rec["status"] in HELD
    if item["kind"] == "control":
        rec["hit_any"] = any(scorer.first_hit_rank(item, [{"text": s["text"], "rider": s["rider"]}]) for s in d["sources"])
    return rec


def main():
    flow, tag = sys.argv[1], sys.argv[2]
    items = json.loads((ROOT / "eval" / "multiturn" / "set4.json").read_text(encoding="utf-8"))
    server.system()
    before = dict(server.USAGE)
    start = time.perf_counter()
    with ThreadPoolExecutor(4) as pool:
        rows = list(pool.map(lambda it: one(it, flow), items))
    total = time.perf_counter() - start
    ok = [r for r in rows if "error" not in r]
    rate = lambda xs, f: round(sum(1 for x in xs if f(x)) / len(xs), 3) if xs else None
    by = lambda k: [r for r in ok if r["kind"] == k]
    calls = server.USAGE["calls"] - before["calls"] + sum((r["usage"] or {}).get("calls", 0) for r in ok)
    inp = server.USAGE["input"] - before["input"] + sum((r["usage"] or {}).get("input", 0) for r in ok)
    out = server.USAGE["output"] - before["output"] + sum((r["usage"] or {}).get("output", 0) for r in ok)
    s = {"flow": flow, "tag": tag, "turns": len(items), "errors": len(rows) - len(ok),
         "ambiguous_held": rate(by("ambiguous"), lambda r: r["held"]), "ambiguous_n": len(by("ambiguous")),
         "borderline_held": rate(by("borderline"), lambda r: r["held"]), "borderline_n": len(by("borderline")),
         "borderline_answered_with_cite": rate(by("borderline"), lambda r: not r["held"] and r["n_cite"] > 0),
         "control_false_hold": rate(by("control"), lambda r: r["held"]), "control_hit": rate(by("control"), lambda r: r.get("hit_any")),
         "control_n": len(by("control")), "total_min": round(total / 60, 1), "per_turn_sec": round(total / len(items), 1),
         "api_calls_per_turn": round(calls / len(items), 2), "input_tokens_per_turn": round(inp / len(items)), "output_tokens_per_turn": round(out / len(items))}
    print(json.dumps(s, ensure_ascii=False), flush=True)
    (ROOT / "eval" / "multiturn" / f"single_{flow}_{tag}.json").write_text(json.dumps({"summary": s, "rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
