"""Run 26 3단계: KURE-nano 순위 모델을 학습용 질문의 후보 그룹으로 미세조정한다.
  .venv-gpu\Scripts\python.exe -I -X utf8 eval\train_rerank.py   (HF_HUB_OFFLINE=1)
저장: eval/runs/kure_ft/best (검증 최고 epoch), 결과 eval/runs/train_rerank_result.json
"""
import hashlib
import json
import random
import sys
from pathlib import Path

import torch

EVAL = Path(__file__).resolve().parent
ROOT = EVAL.parent
sys.path.insert(0, str(EVAL))
sys.path.insert(0, str(ROOT / "contest"))
import scorer  # noqa: E402

REPO, REV = "nlpai-lab/KURE-Reranker-nano", "ad02a90a6bb00811bc9bfe9fdf2f0fdb7f89ad64"
SEED, LR, EPOCHS, GROUP, BATCH_GROUPS, NEG = 20261206, 2e-5, 2, 8, 4, 7
OUT = EVAL / "runs" / "kure_ft"
CACHE = ROOT / "contest" / "cache" / "rerank_scores_kure.json"


def scored(c):
    """순위 모델에 들어간 문자열 재구성: 트리 창은 '헤더\n본문', 옛 청크는 본문 전체."""
    return c["text"] if c["text"].startswith(c["header"]) else f"{c['header']}\n{c.get('shown', c['text'])}"


def is_pos(item, c):
    for e in item["evidences"]:
        if item.get("rider_specified") and c["rider"] != e["rider"]:
            continue
        if scorer.is_hit(e["text"], c["text"]):
            return True
    return False


def load(name_path, key):
    items = {i["id"]: i for i in json.loads(name_path.read_text(encoding="utf-8"))}
    rows = json.loads((EVAL / "runs" / key[0]).read_text(encoding="utf-8"))[key[1]]
    return [(items[r["id"]], r["candidates"]) for r in rows]


def rank_metrics(model, data, batch=32):
    ranks_new, ranks_old = [], []
    model.model.eval()
    for item, cands in data:
        pairs = [(item["question"], scored(c)) for c in cands]
        with torch.no_grad():
            s = model.predict(pairs, batch_size=batch, show_progress_bar=False)
        order = sorted(range(len(cands)), key=lambda i: -float(s[i]))
        ranks_new.append(scorer.first_hit_rank(item, [cands[i] for i in order]))
        ranks_old.append(scorer.first_hit_rank(item, cands))
    return ranks_new, ranks_old


def main():
    from sentence_transformers import CrossEncoder
    rng = random.Random(SEED)
    torch.manual_seed(SEED)
    train_all = load(EVAL / "train" / "set.json", ("llm_candidates_top20_train.json", "train"))
    # 후보 문자열 재구성 검증: 캐시에 있는 비율
    cache = json.loads(CACHE.read_text(encoding="utf-8"))
    probe = [(i["question"], c) for i, cs in train_all[:100] for c in cs]
    hit = sum(hashlib.sha1(f"{q}\x00{scored(c)}".encode("utf-8")).hexdigest() in cache for q, c in probe)
    print(f"입력 재구성 검증: 캐시 적중 {hit}/{len(probe)}", flush=True)
    if hit < 0.99 * len(probe):
        sys.exit("입력 재구성이 기존과 다릅니다")
    groups = []
    for item, cands in train_all:
        pos = [c for c in cands if is_pos(item, c)]
        neg = [c for c in cands if not is_pos(item, c)]
        if pos and len(neg) >= NEG:
            groups.append((item, pos, neg))
    split = {i["id"]: i["split"] for i, _ in train_all}
    train = [g for g in groups if split[g[0]["id"]] == "train"]
    val = [(i, cs) for i, cs in train_all if split[i["id"]] == "val" and any(is_pos(i, c) for c in cs)]
    print(f"학습 그룹 {len(train)}, 검증 {len(val)}", flush=True)

    model = CrossEncoder(REPO, revision=REV, device="cuda", max_length=512, local_files_only=True)
    net, tok = model.model, model.tokenizer
    base_new, base_old = rank_metrics(model, val)
    print("검증 기준(nano 원래):", scorer.summarize(base_old), flush=True)
    steps = EPOCHS * (len(train) // BATCH_GROUPS)
    opt = torch.optim.AdamW(net.parameters(), lr=LR, weight_decay=0.01)
    sched = torch.optim.lr_scheduler.LambdaLR(opt, lambda s: min(1.0, (s + 1) / (0.1 * steps)) * max(0.0, (steps - s) / steps))
    scaler = torch.amp.GradScaler()
    best, history, step = -1.0, [], 0
    for epoch in range(1, EPOCHS + 1):
        rng.shuffle(train)
        net.train()
        for b in range(0, len(train) - BATCH_GROUPS + 1, BATCH_GROUPS):
            batch = train[b:b + BATCH_GROUPS]
            loss_sum = 0.0
            for item, pos, neg in batch:  # 그룹 하나씩 계산해 기울기를 누적(메모리 절약)
                cs = [rng.choice(pos)] + rng.sample(neg, NEG)
                enc = tok([item["question"]] * GROUP, [scored(c) for c in cs], truncation="only_second", max_length=512,
                          padding=True, return_tensors="pt").to("cuda")
                with torch.autocast("cuda", dtype=torch.float16):
                    logits = net(**enc).logits.view(-1).float()
                loss = torch.nn.functional.cross_entropy(logits.unsqueeze(0), torch.zeros(1, dtype=torch.long, device="cuda")) / BATCH_GROUPS
                scaler.scale(loss).backward()
                loss_sum += loss.item()
            scaler.unscale_(opt)
            torch.nn.utils.clip_grad_norm_(net.parameters(), 1.0)
            scaler.step(opt); scaler.update(); opt.zero_grad(set_to_none=True); sched.step(); step += 1
            if step % 20 == 0:
                print(f"epoch {epoch} step {step}/{steps} loss {loss_sum:.4f}", flush=True)
        new, _ = rank_metrics(model, val)
        m = scorer.summarize(new)
        history.append({"epoch": epoch, **m})
        print(f"epoch {epoch} 검증:", m, flush=True)
        if m["mrr@5"] > best:
            best = m["mrr@5"]
            OUT.mkdir(parents=True, exist_ok=True)
            model.save_pretrained(str(OUT / "best"))
    (EVAL / "runs" / "train_rerank_result.json").write_text(json.dumps(
        {"val_base": scorer.summarize(base_old), "history": history, "groups": len(train)}, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
