"""실습 3: chunks.jsonl을 multilingual-e5-small로 임베딩해 chroma_db(컬렉션 policy)에 저장.

실행 (프로젝트 루트에서):
    .venv\\Scripts\\python.exe -I -X utf8 lab\\build_db.py
"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import search  # noqa: E402


def main():
    records = [json.loads(line) for line in search.CHUNKS.read_text(encoding="utf-8").splitlines()]

    start = time.perf_counter()
    model = search.model()
    print(f"모델 준비 {time.perf_counter() - start:.1f}초, 최대 입력 {model.max_seq_length}토큰")

    tokens = [len(model.tokenizer("passage: " + r["text"])["input_ids"]) for r in records]
    over = sum(n > model.max_seq_length for n in tokens)
    print(f"청크 {len(records)}개, 토큰 수 최소 {min(tokens)} / 최대 {max(tokens)}, 입력 한도 초과 {over}개")

    start = time.perf_counter()
    vectors = search.embed([r["text"] for r in records], "passage: ")
    print(f"임베딩 {time.perf_counter() - start:.1f}초, 벡터 크기 {vectors.shape}")

    client = search.client()
    if search.COLLECTION in [c.name for c in client.list_collections()]:
        client.delete_collection(search.COLLECTION)  # 다시 실행해도 같은 DB가 되도록 새로 만든다
    collection = client.create_collection(search.COLLECTION, metadata={"hnsw:space": "cosine"},
                                          embedding_function=None)
    collection.add(ids=[r["chunk_id"] for r in records], embeddings=vectors.tolist(),
                   documents=[r["text"] for r in records],
                   metadatas=[{k: r[k] for k in ("page", "section", "clause")} for r in records])
    print(f"저장: {search.DB_DIR} / 컬렉션 {search.COLLECTION} {collection.count()}개")


if __name__ == "__main__":
    main()
