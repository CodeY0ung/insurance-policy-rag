"""질문 1개의 단계별 시간(Run 36 보조). Haiku + Qwen 재정렬(agent 흐름). 후속 질문 1개를 앞 대화와 함께 넣어 8단계를 모두 지나게 한다.
각 단계가 끝날 때마다 한 줄씩 찍는다. 실행: CHAT_LLM=api CHAT_RERANK=qlora RAG_DEVICE=cpu RAG_EMBED_DEVICE=cpu HF_HUB_OFFLINE=1 .venv-gpu\Scripts\python.exe -u -I -X utf8 eval\time_one.py
"""
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "chatbot"))
import server  # noqa: E402  (contest 경로를 sys.path에 넣는다)
import agent  # noqa: E402
import local_rerank  # noqa: E402

START = time.perf_counter()
ROWS = []


def wrap(owner, name, label, describe=None):
    orig = getattr(owner, name)

    def inner(*a, **k):
        t = time.perf_counter()
        out = orig(*a, **k)
        dt = time.perf_counter() - t
        text = label(a, k) if callable(label) else label
        ROWS.append((text, dt))
        print(f"[{time.perf_counter() - START:6.1f}s] {text}: {dt:.1f}초", flush=True)
        return out
    setattr(owner, name, inner)


def call_label(a, k):  # Haiku 호출은 시스템 프롬프트로 단계를 구분한다
    s = k["system"]
    s = s if isinstance(s, str) else s[0]["text"]
    for key, name in (("분류한다", "3 의도 분류(Haiku)"), ("검색을 담당", "4a 도구 호출 요청(Haiku)"), ("판정한다", "5 근거 판정(Haiku)"),
                      ("약관 조회 도우미", "6·7 답변+JSON(Haiku)")):
        if key in s:
            return name
    return "Haiku 호출(기타)"


system = server.system()
print(f"[{time.perf_counter() - START:6.1f}s] 검색 모델 준비 완료(이 시간은 서버 시작 때 한 번만 든다)", flush=True)
START = time.perf_counter()
ROWS.clear()
wrap(server, "rewrite", "2 질의 재작성(Haiku)")
wrap(system, "search", "4b-1 약관 검색(CPU: 임베딩+BM25+KURE-nano)")
wrap(local_rerank, "_load", "4b-2 Qwen 재정렬 모델 올리기(디스크 -> GPU)")
wrap(local_rerank, "reorder", "4b-3 Qwen 후보 20개 재정렬(올리기 제외 값은 위 두 줄 차이)")
wrap(agent.Turn, "call", call_label)
items = json.loads((ROOT / "eval" / "multiturn" / "set.json").read_text(encoding="utf-8"))
server.FLOW = "agent"
out = []
for n, idx in enumerate((5, 7), 1):  # 같은 프로세스에서 질문 2개를 연달아 넣는다(둘째는 모델이 이미 올라간 상태)
    item = items[idx]
    history = [{"q": item["turns"][0]["q"], "a": "(앞 답변 요약)"}]
    ROWS.clear()
    print(f"===== 질문 {n} =====", flush=True)
    START = time.perf_counter()
    d = server.answer(item["turns"][1]["q"], history, {}, {})
    total = time.perf_counter() - START
    print(f"[{total:6.1f}s] 질문 {n} 합계. 상태={d.get('answer_status')} 근거점수={d.get('evidence_score')} Haiku {d['usage']['calls']}회", flush=True)
    out.append({"n": n, "rows": list(ROWS), "total": total, "answer": d.get("answer"), "citations": d.get("citations")})
(ROOT / "eval" / "multiturn" / f"time_two{os.environ.get('TIME_TAG', '')}.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
