"""실습 3: 임베딩 검색. 다른 코드에서는 vector_search(query, k)를 불러 쓴다.

DB 만들기:  .venv\\Scripts\\python.exe -I -X utf8 lab\\build_db.py
"""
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
    return SentenceTransformer(MODEL, revision=REVISION, device="cpu")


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
