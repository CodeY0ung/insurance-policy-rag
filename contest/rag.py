"""전체 검색 단계: 벡터 검색 + BM25 -> RRF 결합 -> 리랭킹. 설정은 수업 실습 4~5 (docs/lab_requirements.md).

색인은 contest/baseline.py가 만든 것을 그대로 쓴다 (정제 없음).
  retrieve(query, k=5) -> [{chunk_id, page, rider, clause, text, score}]  (score = 리랭커 점수)
"""
import re
import sys
from functools import lru_cache
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import baseline  # noqa: E402

CANDIDATES, RRF_K = 20, 60
RERANKER = "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"
RERANKER_REVISION = "1427fd652930e4ba29e8149678df786c240d8825"
DEVICE = __import__("os").environ.get("RAG_DEVICE", "cpu")  # 리랭커 장치. 기본 CPU, GPU 환경(.venv-gpu)에서는 cuda (run_log Run 12)
EMBED_DEVICE = __import__("os").environ.get("RAG_EMBED_DEVICE", "cpu")  # arctic-ko 등 추가 임베딩 장치 (Run 14)
CONTENT_TAGS = ("NN", "NR", "NP", "VV", "VA", "MAG", "XR", "SL", "SH", "SN")  # 조사·어미·기호를 뺀 내용어
CLAUSE = re.compile(r"^[#\-\s*]*(제\s*\d+\s*조(?:의\s*\d+)?\s+[^\n]{1,50}?)\s*$")


@lru_cache(maxsize=1)
def corpus():
    """chunk_id -> 청크. clause는 문서 순서에서 마지막으로 나온 조 제목 줄을 이어받은 근사값이다."""
    data = baseline.collection().get(include=["documents", "metadatas"])
    result, clause, rider = {}, "", None
    for chunk_id, meta, text in sorted(zip(data["ids"], data["metadatas"], data["documents"])):
        if meta["rider"] != rider:
            rider, clause = meta["rider"], ""
        lines = text.split("\n")
        titles = [(n, m.group(1)) for n, line in enumerate(lines) if (m := CLAUSE.match(line))]
        starts_with_title = bool(titles) and not any(l.strip() for l in lines[:titles[0][0]])
        shown = titles[0][1] if starts_with_title else (clause or (titles[0][1] if titles else ""))
        if titles:
            clause = titles[-1][1]
        result[chunk_id] = {"chunk_id": chunk_id, **meta, "clause": shown, "text": text}
    return result


@lru_cache(maxsize=1)
def tokenizer():
    from kiwipiepy import Kiwi
    return Kiwi()


def tokens(text):
    return [t.form.lower() for t in tokenizer().tokenize(text) if t.tag.startswith(CONTENT_TAGS)]


@lru_cache(maxsize=1)
def bm25_index():
    from rank_bm25 import BM25Okapi
    ids = list(corpus())
    return ids, BM25Okapi([tokens(corpus()[i]["text"]) for i in ids])


def with_score(chunk_id, score):
    return {**corpus()[chunk_id], "score": float(score)}


def vector_search(query, k=5):
    return [with_score(c["chunk_id"], c["score"]) for c in baseline.retrieve(query, k)]


def bm25_search(query, k=5):
    ids, index = bm25_index()
    scores = index.get_scores(tokens(query))
    order = sorted(range(len(ids)), key=lambda i: (-scores[i], ids[i]))[:k]
    return [with_score(ids[i], scores[i]) for i in order if scores[i] > 0]


def fuse(lists, k):
    """RRF: 각 목록의 순위 r에 1/(60+r)을 주고 더한다."""
    total = {}
    for results in lists:
        for rank, c in enumerate(results, 1):
            total[c["chunk_id"]] = total.get(c["chunk_id"], 0.0) + 1 / (RRF_K + rank)
    return [with_score(i, s) for i, s in sorted(total.items(), key=lambda x: (-x[1], x[0]))[:k]]


def hybrid_search(query, k=5):
    return fuse([vector_search(query, CANDIDATES), bm25_search(query, CANDIDATES)], k)


@lru_cache(maxsize=1)
def reranker():
    from sentence_transformers import CrossEncoder
    return CrossEncoder(RERANKER, revision=RERANKER_REVISION, device=DEVICE, max_length=512, local_files_only=True)


def rerank(query, candidates, k=5):
    import torch
    scores = reranker().predict([(query, c["text"]) for c in candidates], activation_fn=torch.nn.Identity(),
                                show_progress_bar=False)
    order = sorted(range(len(candidates)), key=lambda i: (-float(scores[i]), i))[:k]
    return [{**candidates[i], "score": float(scores[i])} for i in order]


def retrieve(query, k=5):
    return rerank(query, hybrid_search(query, CANDIDATES), k)
