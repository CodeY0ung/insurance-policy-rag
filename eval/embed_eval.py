"""Run 14 1단계: 벡터 검색 모델만 바꿔, 정답 단위가 상위 40에 드는 문항 수를 비교한다 (리랭커 없음).

  HF_HUB_OFFLINE=1 .venv-gpu\\Scripts\\python.exe -I -X utf8 eval\\embed_eval.py
검색 단위와 색인 글(경로 머리말 포함)은 기준 구성(문서 트리 G)과 같다. 특약 이름 필터를 적용한 뒤의 순위를 본다.
새 모델의 문서 임베딩은 contest/cache/emb_<모델>_<글 해시>.npy에 저장한다. 대회 질문, 확인용 문항은 읽지 않는다.
"""
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

EVAL = Path(__file__).resolve().parent
sys.path.insert(0, str(EVAL))
sys.path.insert(0, str(EVAL.parent / "contest"))
import pipeline  # noqa: E402
import tree_eval  # noqa: E402
import tree_pipeline  # noqa: E402

MODELS = {  # 이름: (저장소, revision, 질의 접두어, 문서 접두어)
    "e5-small-ko-v2": ("dragonkue/multilingual-e5-small-ko-v2", "fcfc26bf355882620c48df58be112275bd756f50",
                       "query: ", "passage: "),
    "arctic-ko": ("dragonkue/snowflake-arctic-embed-l-v2.0-ko", "55ec6e9358a56d56af759bc8372e970caf8c305f",
                  "query: ", ""),
}
SETS = {"dev": EVAL / "v2" / "dev.json", "image_tune": EVAL / "v3" / "image_tune.json", "v4": EVAL / "v4" / "set.json"}
GAP = {"v055", "v092", "v122", "i060", "w010", "w015", "w020", "w029", "w091", "w125", "w129", "w138"}  # run_log 실패 분석
K = 40


def encoder(name):
    from sentence_transformers import SentenceTransformer
    repo, revision, query_prefix, passage_prefix = MODELS[name]
    model = SentenceTransformer(repo, revision=revision, device="cuda", local_files_only=True)
    model.max_seq_length = 512

    def embed(texts, prefix):
        return np.asarray(model.encode([prefix + t for t in texts], batch_size=32, normalize_embeddings=True,
                                       show_progress_bar=False), dtype=np.float32)
    return embed, query_prefix, passage_prefix


def main():
    system = tree_pipeline.TreePipeline(depth=40, **{k: True for k in tree_pipeline.OPTIONS})
    items = {name: json.loads(path.read_text(encoding="utf-8")) for name, path in SETS.items()}
    golds = {}
    for name, group in items.items():
        for item in group:
            golds[item["id"]] = {i for i, unit in enumerate(system.chunks) if tree_eval.holds(item, unit["windows"])}
    print("정답 단위 계산 완료", flush=True)

    def rank_of(item, ranked):
        allowed = system.named_riders(item["question"])
        if allowed:
            ranked = [i for i in ranked if system.chunks[i]["rider"] in allowed]
        position = {i: n for n, i in enumerate(ranked, 1)}
        return min((position.get(i, 99999) for i in golds[item["id"]]), default=None)

    def bm25_top(item):
        allowed = system.named_riders(item["question"])
        ranked = system.keyword(item["question"], len(system.chunks))
        if allowed:
            ranked = [i for i in ranked if system.chunks[i]["rider"] in allowed]
        return set(ranked[:K])

    vectors = {"e5-small (현재)": (system.matrix, lambda q: pipeline.baseline.search.embed([q], "query: ")[0])}
    for name in MODELS:
        embed, query_prefix, passage_prefix = encoder(name)
        key = hashlib.sha1("\x00".join(system.texts).encode("utf-8")).hexdigest()[:16]
        path = pipeline.CACHE / f"emb_{name}_{key}.npy"
        if not path.exists():
            np.save(path, embed(system.texts, passage_prefix))
        vectors[name] = (np.load(path), lambda q, e=embed, p=query_prefix: e([q], p)[0])
        print(f"{name}: 문서 임베딩 {vectors[name][0].shape}", flush=True)

    result = {}
    current = vectors["e5-small (현재)"]
    for set_name, group in items.items():
        bm25 = {it["id"]: bm25_top(it) for it in group}
        old_vec = {it["id"]: set(np.argsort(-(current[0] @ current[1](it["question"])), kind="stable")[:len(system.chunks)])
                   for it in group}
        for model, (matrix, query) in vectors.items():
            ranks, union_old, union_add = {}, 0, 0
            for it in group:
                ranked = list(np.argsort(-(matrix @ query(it["question"])), kind="stable"))
                ranks[it["id"]] = rank_of(it, ranked)
                allowed = system.named_riders(it["question"])
                top = [i for i in ranked if not allowed or system.chunks[i]["rider"] in allowed][:K]
                cur = [i for i in np.argsort(-(current[0] @ current[1](it["question"])), kind="stable")
                       if not allowed or system.chunks[i]["rider"] in allowed][:K]
                gold = golds[it["id"]]
                union_old += bool(gold & (set(cur) | bm25[it["id"]]))
                union_add += bool(gold & (set(top) | set(cur) | bm25[it["id"]]))
            inside = sum(r is not None and r <= K for r in ranks.values())
            gap = [ranks[i["id"]] for i in group if i["id"] in GAP]
            row = {"vector_top40": inside, "n": len(group), "pool_now": union_old,
                   "pool_with_this": union_add, "gap_ranks": gap}
            result.setdefault(set_name, {})[model] = row
            print(f"{set_name} {model}: 벡터 상위 {K} 안 {inside}/{len(group)} | 지금 후보(벡터+BM25) {union_old} -> "
                  f"이 모델 추가 시 {union_add} | 어휘 차이 문항 순위 {gap}", flush=True)
    (EVAL / "runs" / "embed_recall.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
