"""설정으로 바꿔 가며 시험하는 대회용 검색 파이프라인. 평가(eval/tune.py)와 제출(make_submission.py)이 같은 코드를 쓴다.

뼈대는 수업 원본의 Baseline 제출(294쪽, pymupdf4llm, 500/100, e5-small)이고, 설정 하나씩을 바꾼다.
벡터 검색은 저장 순서와 무관하게 같은 결과가 나오도록 전수 비교한다 (Chroma 근사 검색은 실행마다 결과가 달라질 수 있었다).
passage(제출·채점 글)는 항상 파서가 낸 청크 글 그대로이고, context 설정은 색인·리랭킹에 보는 글에만 적용한다.
특약 이름 규칙(rider_filter)의 특약 목록은 약관 PDF 목차에서 만든다. 특정 질문에 맞춘 규칙은 없다.
"""
import hashlib
import json
import sys
from functools import lru_cache
from pathlib import Path

import numpy as np

CONTEST = Path(__file__).resolve().parent
sys.path.insert(0, str(CONTEST))
import baseline  # noqa: E402
import build_eval  # noqa: E402
import clean  # noqa: E402
import rag  # noqa: E402
import scorer  # noqa: E402

CACHE = CONTEST / "cache"  # Git 제외. 지우면 다시 만든다.
BASE = {"clean": False, "structure": False, "size": 500, "overlap": 100, "merge_short": False,
        "context": False, "mode": "vector", "pool": 20, "rerank": False, "rider_filter": False}


@lru_cache(maxsize=1)
def raw_pages():
    path = CACHE / "pages_pymupdf4llm.json"
    if not path.exists():
        CACHE.mkdir(exist_ok=True)
        path.write_text(json.dumps(baseline.parse_pages("baseline"), ensure_ascii=False), encoding="utf-8")
    return [tuple(p) for p in json.loads(path.read_text(encoding="utf-8"))]


@lru_cache(maxsize=1)
def rider_starts():
    import pymupdf
    with pymupdf.open(baseline.PDF) as doc:
        return [(page, title) for level, title, page in doc.get_toc() if level == 2]


def split_sections(text):
    """마크다운 제목 줄 앞에서 나눈다."""
    sections, current = [], []
    for line in text.split("\n"):
        if line.startswith("#") and any(l.strip() and not l.startswith("#") for l in current):
            sections.append("\n".join(current))
            current = []
        current.append(line)
    sections.append("\n".join(current))
    return sections


def merge_short(pieces, limit, floor=150):
    """floor자보다 짧은 조각을 같은 쪽의 이웃에 붙인다. 합친 길이가 limit을 넘으면 그대로 둔다."""
    result = []
    for piece in pieces:
        if result and (len(piece) < floor or len(result[-1]) < floor) and len(result[-1]) + len(piece) + 1 <= limit:
            result[-1] = result[-1] + "\n" + piece
        else:
            result.append(piece)
    return result


def make_chunks(config):
    from langchain_text_splitters import RecursiveCharacterTextSplitter
    splitter = RecursiveCharacterTextSplitter(chunk_size=config["size"], chunk_overlap=config["overlap"])
    chunks = []
    for page, text in raw_pages():
        if config["clean"]:
            text = clean.clean_page(text, page)
        pieces = []
        for section in (split_sections(text) if config["structure"] else [text]):
            pieces += splitter.split_text(section)
        if config["merge_short"]:
            pieces = merge_short(pieces, config["size"])
        rider = build_eval.rider_of(page, rider_starts())
        chunks += [{"chunk_id": f"p{page:03d}-{n:02d}", "page": page, "rider": rider, "text": piece}
                   for n, piece in enumerate(pieces)]
    return chunks


def indexed_text(chunk, config):
    """색인과 리랭커가 보는 글. context면 어느 계약의 글인지 앞에 붙인다."""
    if not config["context"]:
        return chunk["text"]
    return f"[{build_eval.short_name(chunk['rider'])}]\n{chunk['text']}"


class Pipeline:
    def __init__(self, **changes):
        unknown = set(changes) - set(BASE)
        if unknown:
            raise ValueError(f"알 수 없는 설정: {unknown}")
        self.config = {**BASE, **changes}
        self.chunks = make_chunks(self.config)
        self.texts = [indexed_text(c, self.config) for c in self.chunks]
        self.matrix = self._embed()
        self._bm25 = None
        names = {build_eval.short_name(title): title for page, title in rider_starts() if 83 <= page < 231}
        self.rider_names = {scorer.normalize(short): title for short, title in names.items()}

    def _embed(self):
        key = hashlib.sha1("\x00".join(self.texts).encode("utf-8")).hexdigest()[:16]
        path = CACHE / f"emb_{key}.npy"
        if path.exists():
            return np.load(path)
        CACHE.mkdir(exist_ok=True)
        matrix = np.asarray(baseline.search.embed(self.texts, "passage: "), dtype=np.float32)
        np.save(path, matrix)
        return matrix

    def vector(self, query, k):
        scores = self.matrix @ baseline.search.embed([query], "query: ")[0]
        return list(np.argsort(-scores, kind="stable")[:k])

    def keyword(self, query, k):
        if self._bm25 is None:
            from rank_bm25 import BM25Okapi
            self._bm25 = BM25Okapi([rag.tokens(t) for t in self.texts])
        scores = self._bm25.get_scores(rag.tokens(query))
        return [i for i in np.argsort(-scores, kind="stable")[:k] if scores[i] > 0]

    def named_riders(self, query):
        flat = scorer.normalize(query)
        return {title for short, title in self.rider_names.items() if short in flat}

    def candidates(self, query, k):
        """결합 순위의 앞 k개 (청크 번호)."""
        config = self.config
        allowed = self.named_riders(query) if config["rider_filter"] else set()
        depth = len(self.chunks) if allowed else max(k, 20)
        lists = [self.vector(query, depth)]
        if config["mode"] == "hybrid":
            lists.append(self.keyword(query, depth))
        if allowed:  # 질문이 특약 이름을 말하면 그 특약의 청크만 후보로 둔다
            lists = [[i for i in ranked if self.chunks[i]["rider"] in allowed][:max(k, 20)] for ranked in lists]
        if config["mode"] != "hybrid":
            return lists[0][:k]
        total = {}
        for ranked in lists:
            for rank, i in enumerate(ranked, 1):
                total[i] = total.get(i, 0.0) + 1 / (rag.RRF_K + rank)
        return [i for i, _ in sorted(total.items(), key=lambda x: (-x[1], x[0]))][:k]

    def rerank(self, query, ids, cache):
        keys = [hashlib.sha1(f"{query}\x00{self.texts[i]}".encode("utf-8")).hexdigest() for i in ids]
        todo = [(key, i) for key, i in zip(keys, ids) if key not in cache]
        if todo:
            import torch
            scores = rag.reranker().predict([(query, self.texts[i]) for _, i in todo],
                                            activation_fn=torch.nn.Identity(), show_progress_bar=False)
            cache.update({key: float(s) for (key, _), s in zip(todo, scores)})
        order = sorted(range(len(ids)), key=lambda n: (-cache[keys[n]], n))
        return [ids[n] for n in order]

    def search(self, query, k=5, cache=None):
        if self.config["rerank"]:
            ids = self.rerank(query, self.candidates(query, self.config["pool"]), {} if cache is None else cache)
        else:
            ids = self.candidates(query, k)
        return [self.chunks[i] for i in ids[:k]]
