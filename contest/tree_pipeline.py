"""문서 트리 검색 (Run 8). 임베딩·BM25·특약 필터·리랭커 모델은 pipeline.Pipeline의 것을 그대로 쓴다.

검색 단위로 후보를 찾고, 각 단위의 제출 창을 리랭커로 채점해 가장 점수가 높은 창을 낸다.
머리말([계약 이름] 또는 경로)은 색인과 리랭커 입력에만 붙이고, 돌려주는 글(passage)에는 넣지 않는다.
"""
import hashlib
import re
import sys
from pathlib import Path

CONTEST = Path(__file__).resolve().parent
sys.path.insert(0, str(CONTEST))
import pipeline  # noqa: E402
import tree  # noqa: E402
import build_eval  # noqa: E402
import rag  # noqa: E402
import scorer  # noqa: E402

OPTIONS = {"path_prefix": False, "table_rows": False, "safety_net": False, "union": False, "dedup": False}
POOL = 20
ARCTIC = ("dragonkue/snowflake-arctic-embed-l-v2.0-ko", "55ec6e9358a56d56af759bc8372e970caf8c305f")  # Run 14
OVERLAP_LIMIT = 0.8  # 같은 계약에서 짧은 쪽 글의 2-gram이 이 비율보다 많이 겹치면 같은 글로 본다


TABLE_RULE = re.compile(r"^\s*\|?(\s*:?-{2,}:?\s*\|)+\s*:?-*:?\s*\|?\s*$")
HEADING = re.compile(r"^\s*#{1,6}\s*")


def strip_markup(text):
    """pymupdf4llm이 넣은 마크다운 표기를 지운다 (Run 15). 약관 글자는 지우지 않는다.
    clean.clean_page가 바닥글, 그림 주석, <br>, 굵게 표시를 먼저 지운 뒤에 쓴다.
    표 구분 줄(|---|)은 줄째로, 표 칸 기호 |는 공백으로, 줄 앞의 제목 기호 #은 지운다."""
    lines = []
    for line in text.split("\n"):
        if TABLE_RULE.match(line):
            continue
        line = re.sub(r"[ \t]{2,}", " ", HEADING.sub("", line).replace("|", " ")).strip()
        if line:
            lines.append(line)
    return "\n".join(lines)


def duplicate(new, chosen):
    flat, grams = scorer.normalize(new["text"]), scorer.bigrams(new["text"])
    for old in chosen:
        if flat == scorer.normalize(old["text"]):
            return True
        if new["rider"] == old["rider"]:
            other = scorer.bigrams(old["text"])
            shorter = min(sum(grams.values()), sum(other.values()))
            if shorter and sum((grams & other).values()) / shorter > OVERLAP_LIMIT:
                return True
    return False


class TreePipeline(pipeline.Pipeline):
    def __init__(self, depth=POOL, dense="e5", clean_net=False, unit_score="best", **options):
        """depth: union일 때 검색 방식마다 가져오는 후보 수 (Run 13).
        dense: 벡터 검색 모델 (Run 14). "e5" 현재 e5-small, "arctic" arctic-ko로 교체, "both" 두 모델을 각각 검색 방식으로."""
        if dense not in ("e5", "arctic", "both"):
            raise ValueError(f"알 수 없는 dense: {dense}")
        self.dense = dense
        if unit_score not in ("best", "mean"):
            raise ValueError(f"알 수 없는 unit_score: {unit_score}")
        self.unit_score = unit_score  # Run 18: 단위의 순위를 최고 창 점수(best) 또는 창 점수 평균(mean)으로
        self.clean_net = bool(clean_net)  # Run 15: 안전망 청크의 마크다운 표기를 지운다 (기본 끔)
        unknown = set(options) - set(OPTIONS)
        if unknown:
            raise ValueError(f"알 수 없는 설정: {unknown}")
        self.depth = int(depth)
        self.options = {**OPTIONS, **options}
        self.config = {**pipeline.BASE, "mode": "hybrid", "rerank": True, "rider_filter": True, "context": True}
        self.chunks = []  # 상속한 검색 함수가 쓰는 이름. 여기서는 '검색 단위'의 목록이다.
        self.texts = []
        for unit in tree.units(self.options["table_rows"]):
            name = build_eval.short_name(unit["rider"])
            windows = [{"text": w["text"], "rider": w["rider"], "page": w["page"], "shown": w.get("shown", w["text"]),
                        "scored": f"[{w['path'] if self.options['path_prefix'] else name}]\n{w.get('shown', w['text'])}"}
                       for w in unit["windows"]]
            self.chunks.append({"kind": unit["kind"], "rider": unit["rider"], "page": unit["page"], "windows": windows})
            self.texts.append(f"[{unit['path'] if self.options['path_prefix'] else name}]\n{unit['body']}")
        if self.options["safety_net"]:  # 현재 구성의 청크를 그대로 검색 단위이자 제출 창으로 더한다
            net_config = {**self.config, "clean": self.clean_net}
            for chunk in pipeline.make_chunks(net_config):
                if self.clean_net:
                    chunk = {**chunk, "text": strip_markup(chunk["text"])}
                    if not chunk["text"]:
                        continue
                text = pipeline.indexed_text(chunk, self.config)
                window = {"text": chunk["text"][:500], "rider": chunk["rider"], "page": chunk["page"], "scored": text}
                self.chunks.append({"kind": "chunk", "rider": chunk["rider"], "page": chunk["page"],
                                    "windows": [window]})
                self.texts.append(text)
        self.matrix = self._embed()
        self._arctic = self._arctic_embed() if dense != "e5" else None
        self._bm25 = None
        names = {build_eval.short_name(title): title for page, title in pipeline.rider_starts() if 83 <= page < 231}
        self.rider_names = {scorer.normalize(short): title for short, title in names.items()}

    def _arctic_embed(self):
        """arctic-ko 문서 임베딩. 질의는 "query: ", 문서는 접두어 없음, 최대 512토큰 (eval/embed_eval.py와 같음)."""
        import numpy as np
        from sentence_transformers import SentenceTransformer
        model = SentenceTransformer(ARCTIC[0], revision=ARCTIC[1], device=rag.EMBED_DEVICE, local_files_only=True)
        model.max_seq_length = 512
        self._arctic_model = model
        key = hashlib.sha1("\x00".join(self.texts).encode("utf-8")).hexdigest()[:16]
        path = pipeline.CACHE / f"emb_arctic-ko_{key}.npy"
        if not path.exists():
            pipeline.CACHE.mkdir(exist_ok=True)
            np.save(path, np.asarray(model.encode(self.texts, batch_size=32, normalize_embeddings=True,
                                                  show_progress_bar=False), dtype=np.float32))
        return np.load(path)

    def arctic(self, query, k):
        import numpy as np
        vector = self._arctic_model.encode(["query: " + query], normalize_embeddings=True, show_progress_bar=False)[0]
        return list(np.argsort(-(self._arctic @ vector), kind="stable")[:k])

    def all_windows(self):
        return [w for unit in self.chunks for w in unit["windows"]]

    def pool(self, query):
        """리랭킹할 검색 단위 번호."""
        if not self.options["union"]:
            return self.candidates(query, POOL)
        allowed = self.named_riders(query)
        depth = len(self.chunks) if allowed else self.depth
        dense = {"e5": [self.vector], "arctic": [self.arctic], "both": [self.vector, self.arctic]}[self.dense]
        lists = [method(query, depth) for method in dense] + [self.keyword(query, depth)]
        if allowed:
            lists = [[i for i in ranked if self.chunks[i]["rider"] in allowed][:self.depth] for ranked in lists]
        total = {}
        for ranked in lists:
            for rank, i in enumerate(ranked, 1):
                total[i] = total.get(i, 0.0) + 1 / (rag.RRF_K + rank)
        return [i for i, _ in sorted(total.items(), key=lambda x: (-x[1], x[0]))]

    def search(self, query, k=5, cache=None):
        cache = {} if cache is None else cache
        ids = self.pool(query)
        pairs = {hashlib.sha1(f"{query}\x00{w['scored']}".encode("utf-8")).hexdigest(): w["scored"]
                 for i in ids for w in self.chunks[i]["windows"]}
        todo = [(key, text) for key, text in pairs.items() if key not in cache]
        if todo:
            import torch
            scores = rag.reranker().predict([(query, text) for _, text in todo],
                                            activation_fn=torch.nn.Identity(), show_progress_bar=False)
            cache.update({key: float(s) for (key, _), s in zip(todo, scores)})

        def score(window):
            return cache[hashlib.sha1(f"{query}\x00{window['scored']}".encode("utf-8")).hexdigest()]

        best = [max(self.chunks[i]["windows"], key=score) for i in ids]  # 동점이면 먼저 만든 창
        if self.unit_score == "mean":  # 제출하는 창은 그대로 최고 점수 창
            unit = [sum(score(w) for w in self.chunks[i]["windows"]) / len(self.chunks[i]["windows"]) for i in ids]
        else:
            unit = [score(w) for w in best]
        order = sorted(range(len(ids)), key=lambda n: (-unit[n], n))
        chosen = []
        for n in order:
            window = best[n]
            same = any(window["text"] == c["text"] and window["rider"] == c["rider"] for c in chosen)
            if same or (self.options["dedup"] and duplicate(window, chosen)):
                continue  # 글자까지 똑같은 passage는 설정과 무관하게 한 번만 낸다
            chosen.append(window)
            if len(chosen) == k:
                break
        return chosen
