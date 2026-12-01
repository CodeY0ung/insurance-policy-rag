"""실습 3~5: 검색 함수. 모두 [{chunk_id, page, clause, text, score}]를 점수가 높은 순서로 돌려준다.

  vector_search(query, k)  실습 3: 임베딩 검색 (score = 코사인 유사도)
  bm25_search(query, k)    실습 4: BM25 (score = BM25 점수)
  hybrid_search(query, k)  실습 4: 두 검색의 Top-20을 RRF(k=60)로 결합 (score = RRF 점수)
  retrieve(query, k=5)     실습 5: hybrid_search 후보 20개를 리랭커로 다시 채점 (score = 리랭커 점수)

DB 만들기:  .venv\\Scripts\\python.exe -I -X utf8 lab\\build_db.py
"""
import json
import os
from functools import lru_cache
from pathlib import Path

os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")

import chromadb  # noqa: E402
from chromadb.config import Settings  # noqa: E402
from sentence_transformers import SentenceTransformer  # noqa: E402

LAB = Path(__file__).resolve().parent
CHUNKS = LAB / "chunks.jsonl"
DB_DIR = LAB / "chroma_db"
COLLECTION = "policy"
MODEL = "intfloat/multilingual-e5-small"
REVISION = "614241f622f53c4eeff9890bdc4f31cfecc418b3"  # 같은 결과가 나오도록 모델 버전을 고정


@lru_cache(maxsize=1)
def model():
    return SentenceTransformer(MODEL, revision=REVISION, device=os.environ.get("RAG_EMBED_DEVICE", "cpu"))


def embed(texts, prefix):
    """e5 모델은 문서에 'passage: ', 질문에 'query: '를 붙여야 한다. 벡터 길이는 1로 맞춘다."""
    return model().encode([prefix + t for t in texts], normalize_embeddings=True)


def client():
    return chromadb.PersistentClient(path=str(DB_DIR), settings=Settings(anonymized_telemetry=False))


@lru_cache(maxsize=1)
def collection():
    # 벡터는 직접 만들어 넣으므로 Chroma의 기본 임베딩 모델은 쓰지 않는다
    return client().get_collection(COLLECTION, embedding_function=None)


def vector_search(query, k=5):
    """반환: [{chunk_id, page, clause, text, score}] (score = 코사인 유사도, 높은 순)"""
    k = max(1, min(int(k), collection().count()))
    result = collection().query(query_embeddings=embed([query], "query: ").tolist(), n_results=k,
                                include=["documents", "metadatas", "distances"])
    return [{"chunk_id": chunk_id, "page": meta["page"], "clause": meta["clause"], "text": text,
             "score": 1.0 - distance}  # Chroma의 코사인 거리 = 1 - 코사인 유사도
            for chunk_id, meta, text, distance in zip(result["ids"][0], result["metadatas"][0],
                                                      result["documents"][0], result["distances"][0])]


# ---------- 실습 4: BM25와 하이브리드 ----------

CANDIDATES, RRF_K = 20, 60
CONTENT_TAGS = ("NN", "NR", "NP", "VV", "VA", "MAG", "XR", "SL", "SH", "SN")  # 조사·어미·기호를 뺀 내용어


@lru_cache(maxsize=1)
def chunk_records():
    """chunks.jsonl -> {chunk_id: 레코드}"""
    rows = [json.loads(line) for line in CHUNKS.read_text(encoding="utf-8").splitlines()]
    return {r["chunk_id"]: r for r in rows}


@lru_cache(maxsize=1)
def tokenizer():
    from kiwipiepy import Kiwi
    return Kiwi()


def tokens(text):
    return [t.form.lower() for t in tokenizer().tokenize(text) if t.tag.startswith(CONTENT_TAGS)]


@lru_cache(maxsize=1)
def bm25_index():
    from rank_bm25 import BM25Okapi
    ids = list(chunk_records())
    return ids, BM25Okapi([tokens(chunk_records()[i]["text"]) for i in ids])


def as_result(chunk_id, score):
    r = chunk_records()[chunk_id]
    return {"chunk_id": chunk_id, "page": r["page"], "clause": r["clause"], "text": r["text"], "score": float(score)}


def bm25_search(query, k=5):
    ids, index = bm25_index()
    scores = index.get_scores(tokens(query))
    order = sorted(range(len(ids)), key=lambda i: (-scores[i], ids[i]))[:k]
    return [as_result(ids[i], scores[i]) for i in order if scores[i] > 0]


def hybrid_search(query, k=5):
    total = {}
    for results in (bm25_search(query, CANDIDATES), vector_search(query, CANDIDATES)):
        for rank, item in enumerate(results, 1):
            total[item["chunk_id"]] = total.get(item["chunk_id"], 0.0) + 1 / (RRF_K + rank)
    best = sorted(total.items(), key=lambda pair: (-pair[1], pair[0]))[:k]
    return [as_result(chunk_id, score) for chunk_id, score in best]


# ---------- 실습 5: 리랭킹 ----------

RERANKER = "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1"
RERANKER_REVISION = "1427fd652930e4ba29e8149678df786c240d8825"


@lru_cache(maxsize=1)
def reranker():
    from sentence_transformers import CrossEncoder
    return CrossEncoder(RERANKER, revision=RERANKER_REVISION, device="cpu", max_length=512, local_files_only=True)


def retrieve(query, k=5):
    import torch
    candidates = hybrid_search(query, CANDIDATES)
    scores = reranker().predict([(query, c["text"]) for c in candidates], activation_fn=torch.nn.Identity(),
                                show_progress_bar=False)
    order = sorted(range(len(candidates)), key=lambda i: (-float(scores[i]), i))[:k]
    return [{**candidates[i], "score": float(scores[i])} for i in order]
