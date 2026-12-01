"""대회 Baseline: 294쪽 전체를 색인하고 벡터 검색 Top-5를 돌려준다.

설정은 수업 Baseline 프롬프트(docs/lab_requirements.md)를 따른다.
  pymupdf4llm(OCR 끔) -> RecursiveCharacterTextSplitter 500자/겹침 100 -> multilingual-e5-small -> Chroma 코사인
쪽 번호를 남기려고 쪽마다 따로 나눈다. 그래서 두 쪽에 걸친 문장은 한 청크에 담기지 않는다.
특약 이름(rider)은 자체 채점에서만 쓰고 검색에는 쓰지 않는다.
변형(실행 인자): baseline = 정제 없음(Run 1), clean = contest/clean.py의 정제 추가

색인 만들기:  .venv\\Scripts\\python.exe -I -X utf8 contest\\baseline.py
"""
import sys
import time
from functools import lru_cache
from pathlib import Path

import pymupdf
import pymupdf4llm
from langchain_text_splitters import RecursiveCharacterTextSplitter

CONTEST = Path(__file__).resolve().parent
ROOT = CONTEST.parent
sys.path.insert(0, str(ROOT / "lab"))
sys.path.insert(0, str(ROOT / "eval"))
sys.path.insert(0, str(CONTEST))
import build_eval  # noqa: E402  (쪽 -> 특약 이름 규칙을 평가셋과 똑같이 쓴다)
import clean  # noqa: E402
import search  # noqa: E402  (임베딩 모델과 리비전 고정)

PDF = ROOT / "lab" / "data" / "policy.pdf"  # scripts/fetch_policy.py가 해시를 확인한 파일
DB_DIR = CONTEST / "chroma_db"
VARIANTS = ("baseline", "clean")  # 이름이 곧 Chroma 컬렉션 이름
CHUNK_SIZE, CHUNK_OVERLAP = 500, 100


def parse_pages(variant="baseline"):
    """[(쪽 번호, 마크다운)]"""
    if variant not in VARIANTS:
        raise ValueError(f"알 수 없는 변형: {variant}")
    parts = pymupdf4llm.to_markdown(str(PDF), page_chunks=True, use_ocr=False)
    with pymupdf.open(PDF) as doc:
        if len(parts) != len(doc):
            raise RuntimeError(f"쪽 수 불일치: 추출 {len(parts)}, 원본 {len(doc)}")
    pages = [(number, part["text"]) for number, part in enumerate(parts, 1)]
    if variant == "clean":
        pages = [(number, clean.clean_page(text, number)) for number, text in pages]
    return pages


def make_chunks(pages):
    with pymupdf.open(PDF) as doc:
        starts = [(page, title) for level, title, page in doc.get_toc() if level == 2]
    splitter = RecursiveCharacterTextSplitter(chunk_size=CHUNK_SIZE, chunk_overlap=CHUNK_OVERLAP)
    chunks = []
    for page, text in pages:
        for number, piece in enumerate(splitter.split_text(text)):
            chunks.append({"chunk_id": f"p{page:03d}-{number:02d}", "page": page,
                           "rider": build_eval.rider_of(page, starts), "text": piece})
    return chunks


def client():
    return search.chromadb.PersistentClient(path=str(DB_DIR), settings=search.Settings(anonymized_telemetry=False))


def build(variant="baseline"):
    start = time.perf_counter()
    pages = parse_pages(variant)
    print(f"추출 {len(pages)}쪽, {time.perf_counter() - start:.0f}초", flush=True)
    chunks = make_chunks(pages)
    lengths = sorted(len(c["text"]) for c in chunks)
    model = search.model()
    over = sum(len(model.tokenizer("passage: " + c["text"])["input_ids"]) > model.max_seq_length for c in chunks)
    print(f"청크 {len(chunks)}개, 글자 수 중앙값 {lengths[len(lengths) // 2]}, 150자 미만 "
          f"{sum(n < 150 for n in lengths)}개, 입력 한도({model.max_seq_length}토큰) 초과 {over}개", flush=True)

    start = time.perf_counter()
    vectors = search.embed([c["text"] for c in chunks], "passage: ")
    print(f"임베딩 {time.perf_counter() - start:.0f}초", flush=True)

    db = client()
    if variant in [c.name for c in db.list_collections()]:
        db.delete_collection(variant)  # 다시 실행해도 같은 DB가 되도록 새로 만든다
    collection = db.create_collection(variant, metadata={"hnsw:space": "cosine"}, embedding_function=None)
    for first in range(0, len(chunks), 500):
        batch = chunks[first:first + 500]
        collection.add(ids=[c["chunk_id"] for c in batch], embeddings=vectors[first:first + 500].tolist(),
                       documents=[c["text"] for c in batch],
                       metadatas=[{"page": c["page"], "rider": c["rider"]} for c in batch])
    print(f"저장: {DB_DIR} / {collection.count()}개")


@lru_cache(maxsize=len(VARIANTS))
def collection(variant="baseline"):
    return client().get_collection(variant, embedding_function=None)


def retrieve(query, k=5, variant="baseline"):
    """반환: 순위 순서의 [{chunk_id, page, rider, text, score}]"""
    result = collection(variant).query(query_embeddings=search.embed([query], "query: ").tolist(), n_results=k,
                                include=["documents", "metadatas", "distances"])
    return [{"chunk_id": chunk_id, **meta, "text": text, "score": 1.0 - distance}
            for chunk_id, meta, text, distance in zip(result["ids"][0], result["metadatas"][0],
                                                      result["documents"][0], result["distances"][0])]


if __name__ == "__main__":
    build(*sys.argv[1:2])
