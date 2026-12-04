"""제출 파일 만들기 (수업 원본 'Baseline 제출'): 질문마다 검색 Top-5 청크 원문을 순위대로 contexts에 넣는다.

  .venv\\Scripts\\python.exe -I -X utf8 contest\\make_submission.py [baseline|tuned] [출력 이름]
-> contest/<출력 이름>.json 과 contest/submit_check[_이름].html (둘 다 Git 제외, 게시·공유 금지)
모든 질문에 같은 코드를 적용한다. 질문 내용과 검색 결과는 화면에 출력하지 않는다. 업로드는 사용자가 한다.
"""
import html
import json
import os
import sys
from pathlib import Path

CONTEST = Path(__file__).resolve().parent
sys.path.insert(0, str(CONTEST))
sys.path.insert(0, str(CONTEST.parent / "scripts"))
import check_submission  # noqa: E402
import pipeline  # noqa: E402

TEMPLATE = CONTEST / "submission_template.json"
MAX_CHARS = 500


RERANKERS = {  # 이름: (저장소, revision, 모델 정밀도). Run 12, Run 16
    "nano": ("nlpai-lab/KURE-Reranker-nano", "ad02a90a6bb00811bc9bfe9fdf2f0fdb7f89ad64", {}),
    "bge": ("dragonkue/bge-reranker-v2-m3-ko", "2aca5884ecac490192af9ebd86836d9073d826cd", {"dtype": "float16"}),
    "kurebase": ("nlpai-lab/KURE-Reranker-base", "0ca23195dc2c37177e7458330e2286e2f9fa04b3", {"dtype": "bfloat16"}),
}


def retriever(name):
    """baseline: 수업 설정(e5-small, 벡터 Top-5). tuned: eval/runs/tuning.json의 채택 구성.
    둘 다 contest/pipeline.py의 전수 비교 검색을 써서 다시 실행해도 같은 결과가 나온다."""
    if name == "baseline":
        config = {}
    elif name == "tuned":
        tuning = CONTEST.parent / "eval" / "runs" / "tuning.json"
        config = json.loads(tuning.read_text(encoding="utf-8"))["selected"]
    elif name in ("tree", "tree_kure", "tree_kure40", "tree_kure40_both", "tree_kure40_arctic",
                  "tree_kure40_both_clean", "tree_kure40_arctic_bge", "tree_kure40_arctic_kurebase",
                  "tree_kure40_arctic_mean", "tree_kure40_arctic_llm", "tree_kure40_arctic_llm20", "tree_kure40_arctic_qlora"):
        # Run 29: 후보 20개를 로컬 QLoRA 재정렬(Opus 없음)
        # Run 18: 단위 순위를 창 점수 평균으로 / Run 17: 상위 10개를 Claude(헤드리스)가 재정렬
        # Run 15: both + 안전망 청크 정제 / Run 16: arctic 교체 구성에서 리랭커만 bge-m3-ko 또는 KURE-base
        # Run 8의 G: 문서 트리 전체 구성 / Run 12: 리랭커만 KURE-Reranker-nano / Run 13: 방식별 후보 수 40
        # Run 14: both = e5-small + arctic-ko 벡터 검색을 함께, arctic = 벡터 검색을 arctic-ko로 교체
        import tree_pipeline
        if name != "tree":
            import rag
            from sentence_transformers import CrossEncoder
            import torch
            repo, revision, kwargs = RERANKERS[name.rsplit("_", 1)[-1] if name.endswith(("_bge", "_kurebase"))
                                               else "nano"]
            kure = CrossEncoder(repo, revision=revision, device=rag.DEVICE, max_length=512, local_files_only=True,
                                model_kwargs={k: getattr(torch, v) for k, v in kwargs.items()})
            rag.reranker = lambda: kure
            print("리랭커:", repo, "@", revision[:7], kwargs, "장치", rag.DEVICE)
        options = {key: True for key in tree_pipeline.OPTIONS}
        depth = 40 if name.startswith("tree_kure40") else 20
        dense = {"tree_kure40_both": "both", "tree_kure40_arctic": "arctic", "tree_kure40_arctic_bge": "arctic",
                 "tree_kure40_arctic_kurebase": "arctic", "tree_kure40_arctic_mean": "arctic", "tree_kure40_arctic_llm": "arctic", "tree_kure40_arctic_llm20": "arctic",
                 "tree_kure40_arctic_qlora": "arctic",
                 "tree_kure40_both_clean": "both"}.get(name, "e5")
        clean_net = name.endswith("_clean")
        system, cache = tree_pipeline.TreePipeline(depth=depth, dense=dense, clean_net=clean_net,
                                                    unit_score="mean" if name.endswith("_mean") else "best",
                                                    **options), {}
        print("설정: 문서 트리", options, "후보 수", depth, "벡터 검색", dense, "안전망 정제", clean_net)
        if name.endswith("_qlora"):  # 온프레미스: nano 순서 상위 20 -> Qwen3-Reranker-4B + QLoRA 어댑터가 재정렬, 외부 전송 없음
            import local_rerank
            scores = local_rerank.disk_cache()
            state = {"n": 0}

            def find(question):
                state["n"] += 1
                result = local_rerank.reorder(question, system.search(question, local_rerank.TOP, cache), 5, scores)
                if state["n"] % 25 == 0:
                    local_rerank.save_cache(scores)
                    print(f"  로컬 재정렬 {state['n']}문항", flush=True)
                return result
            return find
        if name.endswith(("_llm", "_llm20")):  # _llm20: Run 19, 재정렬 후보 20개
            top = 20 if name.endswith("_llm20") else LLM_TOP
            find = lambda question: system.search(question, top, cache)
            find.llm_model = LLM_MODEL
            return find
        return lambda question: system.search(question, 5, cache)
    else:
        raise SystemExit(f"알 수 없는 검색 구성: {name}")
    system, cache = pipeline.Pipeline(**config), {}
    print("설정:", {k: v for k, v in system.config.items() if v != pipeline.BASE[k]} or "수업 Baseline 그대로")
    return lambda question: system.search(question, 5, cache)


LLM_MODEL, LLM_TOP = "claude-opus-5-5", 10  # Run 17


def llm_reorder(rows, model):
    """질문마다 상위 후보를 Claude(헤드리스)가 읽고 순서를 다시 정한다. 프롬프트와 호출은 eval/llm_rerank.py와 같다.
    응답은 contest/cache/llm_rerank_<모델>.json에 저장한다(키는 해시, 값은 번호 순서). 응답이 없으면 리랭커 순서를 쓴다.
    대회 질문과 후보 글이 Anthropic에 전송된다 (사용자 승인 2026-12-02). 화면에는 개수만 출력한다."""
    import hashlib
    import threading
    from concurrent.futures import ThreadPoolExecutor
    sys.path.insert(0, str(CONTEST.parent / "eval"))
    import llm_rerank
    path = CONTEST / "cache" / f"llm_rerank_{model}.json"
    cache = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    lock, state = threading.Lock(), {"calls": 0, "failed": 0, "changed": 0, "errors": {}}

    def one(pair):
        row, found = pair
        text = llm_rerank.prompt_of({"question": row["question"], "candidates": [
            {"header": c["scored"].split("\n", 1)[0], "text": c["text"]} for c in found]})
        key = hashlib.sha1(f"{model}\x00{llm_rerank.SYSTEM}\x00{text}".encode("utf-8")).hexdigest()
        ranking = cache.get(key)
        if ranking is None:
            for attempt in range(2):
                try:
                    ranking = (llm_rerank.api if os.environ.get("LLM_BACKEND") == "api" else llm_rerank.headless)(text, model)
                    break
                except Exception as error:  # 시간 초과, 형식 오류 등. 오류의 종류만 센다(질문·응답 내용은 출력하지 않는다)
                    ranking = None
                    with lock:
                        kind = type(error).__name__
                        state["errors"][kind] = state["errors"].get(kind, 0) + 1
            with lock:
                state["calls"] += 1
                state["failed"] += ranking is None
                if ranking is not None:
                    cache[key] = ranking
                if state["calls"] % 25 == 0:
                    path.write_text(json.dumps(cache), encoding="utf-8")
                    print(f"  LLM 호출 {state['calls']}회", flush=True)
        order = [n - 1 for n in (ranking or []) if isinstance(n, int) and 1 <= n <= len(found)]
        order = list(dict.fromkeys(order)) + [n for n in range(len(found)) if n not in order]
        with lock:
            state["changed"] += order[:1] != [0]
        return row, [found[n] for n in order][:5]

    with ThreadPoolExecutor(4) as pool:
        result = list(pool.map(one, rows))
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(cache), encoding="utf-8")
    print(f"LLM 재정렬: 모델 {model}, 새 호출 {state['calls']}회, 응답 없음 {state['failed']}회, "
          f"1위가 바뀐 질문 {state['changed']}개" + (f", 실패 원인 {state['errors']}" if state["errors"] else ""))
    if llm_rerank.USAGE["calls"]:
        print(f"API 사용량: 호출 {llm_rerank.USAGE['calls']}회, 입력 {llm_rerank.USAGE['input']:,} / 출력 "
              f"{llm_rerank.USAGE['output']:,} 토큰")
    return result


def check_page(rows, path):
    """질문별 Top-5와 쪽 번호 (형식 확인용. 질문별로 근거를 찾거나 결과를 고치지 않는다)."""
    blocks = []
    for row, found in rows:
        items = "".join(f"<li><b>p.{c['page']}</b> ({len(c['text'])}자)<pre>{html.escape(c['text'])}</pre></li>" for c in found)
        blocks.append(f"<details><summary>{row['id']} {html.escape(row['question'])}</summary><ol>{items}</ol></details>")
    path.write_text("<!doctype html><html lang='ko'><head><meta charset='utf-8'><title>제출 형식 확인</title><style>"
                    "body{font-family:'Malgun Gothic',sans-serif;max-width:900px;margin:0 auto;padding:12px}"
                    "details{border:1px solid #ccc;border-radius:6px;padding:6px 10px;margin:6px 0}"
                    "pre{white-space:pre-wrap;font-family:inherit;background:#f4f5f7;padding:6px}</style></head><body>"
                    "<h1>제출 형식 확인 (외부 공유 금지)</h1>" + "".join(blocks) + "</body></html>", encoding="utf-8")


def main(config="baseline", name="submission"):
    template = json.loads(TEMPLATE.read_text(encoding="utf-8-sig"))
    find = retriever(config)
    rows = [(row, find(row["question"])) for row in template["results"]]
    if getattr(find, "llm_model", None):
        rows = llm_reorder(rows, find.llm_model)
    results = [{**row, "contexts": [c["text"][:MAX_CHARS] for c in found]} for row, found in rows]
    out = CONTEST / f"{name}.json"
    out.write_text(json.dumps({**template, "results": results}, ensure_ascii=False, indent=1), encoding="utf-8")
    suffix = "" if name == "submission" else name.replace("submission", "")
    check_page(rows, CONTEST / f"submit_check{suffix}.html")

    errors, warnings = check_submission.check(out, TEMPLATE)
    ids = [r["id"] for r in results]
    expected = [f"q{n:03d}" for n in range(1, 251)]
    print(f"구성 {config} | 질문 {len(results)} | 파일 {out.stat().st_size:,}바이트 | id q001~q250 일치 {ids == expected}")
    print(f"형식 오류 {len(errors)}건, 경고 {len(warnings)}건")
    for line in errors[:5] + warnings[:5]:
        print("  -", line)


if __name__ == "__main__":
    main(*sys.argv[1:3])
