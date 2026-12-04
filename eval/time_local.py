"""챗봇 로컬 모드 한 질문의 구간별 시간 측정(Run 32). v2 dev 질문 5개(seed 5)를 두 번씩 돌린다. 대회 질문은 쓰지 않는다.
구간: 검색(CPU) / 재정렬 모델 올리기 / 후보 20개 재정렬 / 재정렬 모델 내리기 / 답변 모델 올리기 / 답변 생성 / 답변 모델 내리기.
실행: CHAT_LLM=local RAG_DEVICE=cpu RAG_EMBED_DEVICE=cpu HF_HUB_OFFLINE=1 .venv-gpu\Scripts\python.exe -I -X utf8 eval\time_local.py
"""
import json
import os
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("CHAT_LLM", "local")
sys.path.insert(0, str(ROOT / "chatbot"))
import local_llm  # noqa: E402
import local_rerank  # noqa: E402
import server  # noqa: E402


def timed(sink, name, fn):
    start = time.perf_counter()
    out = fn()
    sink[name] = round(time.perf_counter() - start, 2)
    return out


def one(question):
    t = {}
    system = server.system()
    candidates = timed(t, "검색(CPU)", lambda: system.search(question, local_rerank.TOP, {}))
    timed(t, "재정렬 모델 올리기", local_rerank._load)
    found = timed(t, "후보 20개 재정렬", lambda: local_rerank.reorder(question, candidates, 5, {}))
    timed(t, "재정렬 모델 내리기", local_rerank.unload)
    sources = [{"number": n, "rider": w["rider"], "page": w["page"], "text": w["text"]} for n, w in enumerate(found, 1)]
    timed(t, "답변 모델 올리기", local_llm.load)
    res = timed(t, "답변 생성", lambda: local_llm.answer(question, question, [], sources))
    timed(t, "답변 모델 내리기", local_llm.unload)
    t["합계"] = round(sum(t.values()), 2)
    t["답변글자"] = len(res["answer"])
    return t


def main():
    dev = json.loads((ROOT / "eval" / "v2" / "dev.json").read_text(encoding="utf-8"))
    qs = [x["question"] for x in random.Random(5).sample(dev, 5)]
    server.system()
    rows = []
    for n, q in enumerate(qs + qs[:2]):  # 앞 2개는 한 번 더(디스크 캐시가 데워진 뒤 값)
        row = one(q)
        row["회차"] = "처음" if n < 5 else "반복"
        rows.append(row)
        print(json.dumps(row, ensure_ascii=False), flush=True)
    (ROOT / "eval" / "multiturn" / "time_local.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
