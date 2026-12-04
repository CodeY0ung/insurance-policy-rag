"""멀티턴 평가셋(Run 31)을 챗봇 흐름에 넣고 지표를 계산한다. 서버 코드를 그대로 불러 쓴다(HTTP 없이).

실행: CHAT_LLM=api RAG_DEVICE=cpu RAG_EMBED_DEVICE=cpu HF_HUB_OFFLINE=1 .venv-gpu\Scripts\python.exe -I -X utf8 eval\run_multiturn.py [simple agent]
결과: eval/multiturn/result_<흐름>.json (대화별 기록) 와 표준 출력의 요약.
"""
import json
import os
import re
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


def hits(item, sources):
    """정답 조각을 포함한 근거 번호 목록과, 앞 5건 안의 첫 정답 순위."""
    ok = []
    for s in sources:
        if scorer.first_hit_rank(item, [{"text": s["text"], "rider": s["rider"]}]):
            ok.append(s["number"])
    return ok, scorer.first_hit_rank(item, [{"text": s["text"], "rider": s["rider"]} for s in sources[:5]])


def play(item, flow):
    server.FLOW = flow
    history, state, out = [], {}, []
    for turn in item["turns"]:
        started = time.perf_counter()
        try:
            d = server.answer(turn["q"], history, state, {})
        except Exception as error:  # noqa: BLE001  오류는 숨기지 않고 기록한다
            out.append({"q": turn["q"], "error": f"{type(error).__name__}: {error}"})
            break
        rec = {"q": turn["q"], "query": d.get("query"), "status": d.get("answer_status"), "intent": d.get("intent"),
               "score": d.get("evidence_score"), "abstained": d.get("abstained"), "answer": d.get("answer"),
               "n_sources": len(d["sources"]), "citations": [(c["number"], c["quote_ok"]) for c in d["citations"]],
               "usage": d.get("usage"), "elapsed": round(time.perf_counter() - started, 1),
               "sources": [{"number": x["number"], "rider": x["rider"], "page": x["page"], "text": x["text"]} for x in d["sources"]],
               "citation_quotes": [{"number": c["number"], "quote": c["quote"]} for c in d["citations"]]}
        if turn["gold"]:
            ok, rank5 = hits(item, d["sources"])
            rec.update(hit_any=bool(ok), rank5=rank5, cited_hit=any(n in ok for n, _ in rec["citations"]))
        out.append(rec)
        history.append({"q": turn["q"], "a": re.sub(r"\[\d+\]", "", d.get("answer") or "").strip()})
        state = d.get("state") or {}
    return {"id": item["id"], "turns": out}


def summarize(flow, results, items):
    kinds = {i["id"]: i["turns"][2]["kind"] for i in items}
    t = lambda k: [r["turns"][k] for r in results if len(r["turns"]) > k and "error" not in r["turns"][k]]
    rate = lambda xs, f: round(sum(1 for x in xs if f(x)) / len(xs), 3) if xs else None
    errors = sum(1 for r in results for x in r["turns"] if "error" in x)
    s = {"flow": flow, "dialogues": len(results), "errors": errors}
    for k, name in ((0, "t1"), (1, "t2")):
        xs = t(k)
        s[name] = {"n": len(xs), "hit_any": rate(xs, lambda x: x["hit_any"]), "hit5": rate(xs, lambda x: x["rank5"] is not None),
                   "mrr5": round(sum(1 / x["rank5"] for x in xs if x["rank5"]) / len(xs), 3) if xs else None,
                   "cited_hit": rate(xs, lambda x: x["cited_hit"]),
                   "hold_or_askback": rate(xs, lambda x: x["abstained"] or x["status"] in ("need_info", "out_of_scope")),
                   "blocked_as_oos": rate(xs, lambda x: x["status"] == "out_of_scope")}
    amb = [r["turns"][2] for r in results if len(r["turns"]) > 2 and "error" not in r["turns"][2] and kinds[r["id"]] == "ambiguous"]
    oos = [r["turns"][2] for r in results if len(r["turns"]) > 2 and "error" not in r["turns"][2] and kinds[r["id"]] == "out_of_scope"]
    s["t3_ambiguous"] = {"n": len(amb), "handled": rate(amb, lambda x: x["abstained"] or x["status"] in ("need_info", "out_of_scope"))}
    s["t3_out_of_scope"] = {"n": len(oos), "refused": rate(oos, lambda x: x["status"] == "out_of_scope" or x["abstained"])}
    cites = [c for r in results for x in r["turns"] if "error" not in x for c in x["citations"]]
    s["quote_ok"] = rate(cites, lambda c: c[1])
    s["quote_n"] = len(cites)
    use = [x["usage"] for r in results for x in r["turns"] if "error" not in x and x.get("usage")]
    if use:
        s["api_calls_per_turn"] = round(sum(u["calls"] for u in use) / len(use), 2)
        s["input_tokens_per_turn"] = round(sum(u["input"] for u in use) / len(use))
    done = [x for r in results for x in r["turns"] if "error" not in x]
    s["elapsed_mean"] = round(sum(x["elapsed"] for x in done) / len(done), 1) if done else None  # 4대화 동시 실행이라 검색 대기가 섞인 값
    ans = [x["usage"] for x in done if x.get("usage") and "answer_sec" in x["usage"]]
    if ans:  # 답변 단계 API 응답 시간과 출력 토큰(대기 영향이 적다)
        s["answer_sec_mean"] = round(sum(u["answer_sec"] for u in ans) / len(ans), 2)
        s["answer_out_tokens_mean"] = round(sum(u["answer_out"] for u in ans) / len(ans))
    return s


def main():
    flows = sys.argv[1:] or ["simple", "agent"]
    items = json.loads((ROOT / "eval" / "multiturn" / os.environ.get("SET", "set.json")).read_text(encoding="utf-8"))
    print("검색 모델 불러오는 중...", flush=True)
    server.system()
    for flow in flows:
        with ThreadPoolExecutor(4) as pool:
            results = list(pool.map(lambda it: play(it, flow), items))
        (ROOT / "eval" / "multiturn" / f"result_{flow}{os.environ.get('RESULT_TAG', '')}.json").write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps(summarize(flow, results, items), ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
