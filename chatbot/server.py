"""치아보험 약관 조회 웹 챗봇(상담사용, 멀티턴). 상담사가 고객과 통화하며 질문하면 약관 근거를 찾아 안내 문구와 원문을 보여 준다.

검색: 현재 구성(문서 트리 + arctic-ko + BM25 + KURE-nano). 후속 질문("그럼 2년 지나면요?")은 앞 대화를 보고 단독 질문으로 바꿔 검색한다.
답변: 근거 5건만 보고 인용이 달린 답을 쓰고, 근거가 없으면 보류한다.

실행:  .venv-gpu\\Scripts\\python.exe -I -X utf8 chatbot\\server.py [포트 8000]   -> http://127.0.0.1:8000
환경변수: CHAT_FLOW (agent: api 기본, 의도 분류·Function calling·근거 판정 | simple), CHAT_RERANK (qlora 기본: 로컬 QLoRA 재정렬, 후보 수는 CHAT_RERANK_TOP 기본 10, GPU 없으면 none), AGENT_SOFTBLOCK (기본 1: 소프트 차단), RAG_DEVICE / RAG_EMBED_DEVICE (cuda 또는 cpu, 기본 cpu),
          CHAT_LLM (api 기본 | local: 로컬 Qwen3-4B-Instruct, 외부 전송 없음 | none: 검색 결과만), CHAT_MODEL (기본 claude-haiku-5-5).
키는 .env의 ANTHROPIC_API_KEY, 출력하지 않는다. 대화 내용은 서버에 저장하지 않는다(브라우저가 매번 최근 대화를 보낸다).
"""
import json
import os
import sys
import threading
import unicodedata
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "contest"))
sys.path.insert(0, str(HERE))
import prompts  # noqa: E402
import rag  # noqa: E402
import tree_pipeline  # noqa: E402

MODEL = os.environ.get("CHAT_MODEL", "claude-haiku-5-5")
LLM_MODE = os.environ.get("CHAT_LLM", "api")  # api | local | none
USE_LLM = LLM_MODE != "none"
RERANK = os.environ.get("CHAT_RERANK", "qlora")  # none | haiku: 후보 20개를 Haiku가 재정렬(API) | qlora: 후보 20개를 로컬 Qwen3-Reranker-4B(QLoRA)로 재정렬(외부 전송 없음)
FLOW = os.environ.get("CHAT_FLOW", "agent" if LLM_MODE == "api" else "simple")  # agent: 의도 분류·Function calling·근거 판정(api 전용) | simple
RERANK_TOP = int(os.environ.get("CHAT_RERANK_TOP", "10"))  # qlora 재정렬에 넣는 후보 수(Run 37: 10개는 20개 대비 MRR@5 약 -0.004)
MAX_TURNS = 4  # 앞 대화는 최근 4번만 사용
SCHEMA = {"type": "object", "required": ["answer", "citations"], "additionalProperties": False, "properties": {
    "answer": {"type": "string"},
    "citations": {"type": "array", "items": {"type": "object", "required": ["number", "quote"], "additionalProperties": False,
                                              "properties": {"number": {"type": "integer"}, "quote": {"type": "string"}}}}}}
API_EXTRA = "\n9. citations에는 쓴 번호와, 그 문서 본문에서 글자 그대로 복사한 quote를 넣는다."

_system = None
_cache = {}
USAGE = {"calls": 0, "input": 0, "output": 0}
_rr_cache = {}
_lock = threading.Lock()  # 검색·로컬 모델은 한 번에 한 질문씩
_client = None


def system():
    global _system
    if _system is None:
        _system = tree_pipeline.TreePipeline(depth=40, dense="arctic", **{k: True for k in tree_pipeline.OPTIONS})
    return _system


def flat(text):
    return "".join(unicodedata.normalize("NFKC", text).split())


def client():
    global _client
    import anthropic
    from dotenv import load_dotenv
    if _client is None:
        load_dotenv(ROOT / ".env")
        _client = anthropic.Anthropic()
    return _client


def api_text(system_prompt, prompt, max_tokens, schema=None):
    kwargs = dict(model=MODEL, max_tokens=max_tokens, thinking={"type": "disabled"}, system=system_prompt,
                  messages=[{"role": "user", "content": prompt}])
    if schema:
        kwargs["output_config"] = {"format": {"type": "json_schema", "schema": schema}}
    response = client().messages.create(**kwargs)
    USAGE["calls"] += 1  # api_text로 부른 호출의 누적(Run 43 비용 비교용, 동시 실행에서도 합계는 맞다)
    USAGE["input"] += response.usage.input_tokens
    USAGE["output"] += response.usage.output_tokens
    return next(b.text for b in response.content if b.type == "text").strip()


def rewrite(question, history):
    """후속 질문을 단독 질문으로 바꾼다. 앞 대화가 없거나 LLM이 없으면 그대로 쓴다. 실패해도 원래 질문으로 검색한다."""
    if not history or not USE_LLM:
        return question
    try:
        if LLM_MODE == "local":
            import local_llm
            with _lock:
                text = local_llm.generate(prompts.REWRITE_SYSTEM, prompts.rewrite_prompt(question, history), 80)
        else:
            text = api_text(prompts.REWRITE_SYSTEM, prompts.rewrite_prompt(question, history), 200)
        text = text.strip().splitlines()[0].strip(" \"'") if text.strip() else ""
        return text if 5 <= len(text) <= min(200, max(60, 4 * len(question))) else question  # 질문보다 훨씬 긴 설명문이 오면 원래 질문을 쓴다
    except Exception:  # noqa: BLE001
        return question


_hk_cache = {}
HAIKU_RERANK_SCHEMA = {"type": "object", "required": ["ranking"], "additionalProperties": False,
                       "properties": {"ranking": {"type": "array", "items": {"type": "integer"}}}}


def haiku_rerank(query, candidates, k):
    """후보 20개를 Haiku가 읽고 순서를 정한다(Run 33: Qwen 재정렬 대신). eval/llm_rerank.py와 같은 프롬프트. 실패하면 오류를 그대로 낸다."""
    sys.path.insert(0, str(ROOT / "eval"))
    import llm_rerank
    text = llm_rerank.prompt_of({"question": query, "candidates": [{"header": c["scored"].split("\n", 1)[0], "text": c["text"]} for c in candidates]})
    if text not in _hk_cache:
        reply = api_text(llm_rerank.SYSTEM, text, 1500, HAIKU_RERANK_SCHEMA)
        _hk_cache[text] = json.loads(reply[reply.index("{"):reply.rindex("}") + 1])["ranking"]
    order = [n - 1 for n in _hk_cache[text] if isinstance(n, int) and 1 <= n <= len(candidates)]
    order = list(dict.fromkeys(order)) + [n for n in range(len(candidates)) if n not in order]
    return [candidates[n] for n in order][:k]


def retrieve(query, k):
    """약관 검색(재정렬 설정에 따라). search_policy 도구와 simple 흐름이 함께 쓴다."""
    if RERANK == "haiku":
        with _lock:
            candidates = system().search(query, 20, _cache)
        return haiku_rerank(query, candidates, k)
    with _lock:
        if RERANK == "qlora":
            import local_rerank
            candidates = system().search(query, RERANK_TOP, _cache)
            if LLM_MODE == "local":  # 6GB GPU: 답변 모델을 내리고 재정렬 모델을 올린다(끝나면 재정렬 모델을 내린다)
                import local_llm
                local_llm.unload()
            found = local_rerank.reorder(query, candidates, k, _rr_cache)
            if LLM_MODE == "local":
                local_rerank.unload()
            return found
        return system().search(query, k, _cache)


def answer(question, history, state=None, contract=None):
    history = [{"q": str(t.get("q", ""))[:300], "a": str(t.get("a", ""))[:600]} for t in history[-MAX_TURNS:]]
    query = rewrite(question, history)
    if FLOW == "agent":
        import agent
        state = state if isinstance(state, dict) else {}
        contract = {k: str(v)[:200] for k, v in (contract or {}).items() if k in ("join_date", "riders", "note")}
        result = agent.run(client(), MODEL, question, query, history, state, contract, retrieve)
        result.pop("reasoning", None)  # 상담사에게 보이지 않는 대조 메모
        return result
    found = retrieve(query, 5)
    sources = [{"number": n, "rider": w["rider"], "page": w["page"], "text": w["text"]} for n, w in enumerate(found, 1)]
    result = {"query": query, "answer": None, "citations": [], "sources": sources, "abstained": False}
    if not USE_LLM:
        result["answer"] = "(LLM 없이 검색 결과만 표시합니다.)"
        return result
    if LLM_MODE == "local":
        import local_llm
        with _lock:
            result.update(local_llm.answer(question, query, history, sources))
        return result
    prompt = prompts.answer_prompt(question, query, history, sources, with_boundaries=True)
    text = api_text(prompts.RULES + API_EXTRA, prompt, 1500, SCHEMA)
    output = json.loads(text[text.index("{"):text.rindex("}") + 1])
    citations = []
    for item in output["citations"]:
        n = item["number"]
        src = sources[n - 1] if 1 <= n <= len(sources) else None
        citations.append({"number": n, "page": src and src["page"], "rider": src and src["rider"], "quote": item["quote"],
                          "quote_ok": bool(src) and bool(flat(item["quote"])) and flat(item["quote"]) in flat(src["text"])})
    result.update(answer=output["answer"], citations=citations,
                  abstained=output["answer"].strip().startswith(prompts.REFUSAL.rstrip(".")) and not citations)
    return result


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # 질문 내용을 로그에 남기지 않는다
        pass

    def _send(self, code, body, kind):
        data = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            self._send(200, (HERE / "index.html").read_bytes(), "text/html; charset=utf-8")
        else:
            self._send(404, "not found", "text/plain; charset=utf-8")

    def do_POST(self):
        if self.path != "/ask":
            return self._send(404, "not found", "text/plain; charset=utf-8")
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
            question = str(body.get("question", "")).strip()[:300]
            history = body.get("history") or []
            if not question:
                return self._send(400, json.dumps({"error": "질문을 입력하세요."}, ensure_ascii=False), "application/json; charset=utf-8")
            self._send(200, json.dumps(answer(question, history, body.get("state"), body.get("contract")), ensure_ascii=False), "application/json; charset=utf-8")
        except Exception as error:  # noqa: BLE001
            self._send(500, json.dumps({"error": f"처리 중 오류: {type(error).__name__}"}, ensure_ascii=False), "application/json; charset=utf-8")


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8000
    print("검색 모델을 불러오는 중...", flush=True)
    with _lock:
        system()
    print(f"준비 완료: http://127.0.0.1:{port}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
