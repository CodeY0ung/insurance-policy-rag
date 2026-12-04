"""Run 28: Qwen3-Reranker-4B(4비트)에 LoRA를 학습해 약관 질문-후보 채점(yes/no)을 미세조정한다.
  HF_HUB_OFFLINE=1 .venv-gpu\\Scripts\\python.exe -I -X utf8 eval\\train_qlora.py smoke        # 6그룹 속도·메모리만
  HF_HUB_OFFLINE=1 .venv-gpu\\Scripts\\python.exe -I -X utf8 eval\\train_qlora.py train [Run26 추가 그룹 수 0]
저장: eval/runs/qlora_rr/ (LoRA 어댑터), 학습 곡선 eval/runs/train_qlora_log.json
"""
import json
import random
import sys
import time
from pathlib import Path

EVAL = Path(__file__).resolve().parent
sys.path.insert(0, str(EVAL))
import local_common as lc  # noqa: E402
import local_stage2 as s2  # noqa: E402
import scorer  # noqa: E402

SEED, LR, ACCUM, GROUP, NEG = 20261208, 1e-4, 4, 6, 5
OUT = EVAL / "runs" / "qlora_rr"


def is_pos(item, c):
    return any(scorer.is_hit(e["text"], c["text"]) and (not item.get("rider_specified") or c["rider"] == e["rider"])
               for e in item["evidences"])


def build_groups(extra26):
    """[(질문, 정답 후보 목록, 오답 후보 목록, split)] 반환."""
    out = []
    items2 = {i["id"]: i for i in json.loads((EVAL / "train2" / "set.json").read_text(encoding="utf-8"))}
    rows2 = json.loads((EVAL / "runs" / "llm_candidates_top20_train2.json").read_text(encoding="utf-8"))["train2"]
    labels = json.loads((EVAL / "train2" / "labels.json").read_text(encoding="utf-8"))
    skipped = 0
    for row in rows2:
        item = items2.get(row["id"])
        if not item:
            continue
        hits = {n for n, c in enumerate(row["candidates"], 1) if is_pos(item, c)}
        lab = labels.get(row["id"])
        if lab:
            c, s = set(lab["construct"]), set(lab["sonnet"] or [])
            if not c or not s or not (c & s):
                skipped += 1
                continue
            hits = c | s
        if hits:
            pos = [row["candidates"][n - 1] for n in sorted(hits)]
            neg = [c for n, c in enumerate(row["candidates"], 1) if n not in hits]
            if len(neg) >= NEG:
                out.append((row["question"], pos, neg, item["split"]))
    n2 = sum(g[3] == "train" for g in out)
    if extra26:
        items = {i["id"]: i for i in json.loads((EVAL / "train" / "set.json").read_text(encoding="utf-8"))}
        rows = json.loads((EVAL / "runs" / "llm_candidates_top20_train.json").read_text(encoding="utf-8"))["train"]
        added = 0
        for row in rows:
            item = items.get(row["id"])
            if not item or item["split"] != "train" or added >= extra26:
                continue
            pos = [c for c in row["candidates"] if is_pos(item, c)]
            neg = [c for c in row["candidates"] if c not in pos]
            if pos and len(neg) >= NEG:
                out.append((row["question"], pos, neg, "train"))
                added += 1
    print(f"학습 그룹 {sum(g[3] == 'train' for g in out)} (Run 27 {n2} + Run 26 추가), "
          f"검증 {sum(g[3] == 'val' for g in out)}, 제외 {skipped}", flush=True)
    return out


def load_model():
    import torch
    from peft import LoraConfig, get_peft_model
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
    path = s2.snapshot()
    tok = AutoTokenizer.from_pretrained(path, padding_side="left")
    model = AutoModelForCausalLM.from_pretrained(path, quantization_config=BitsAndBytesConfig(
        load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=torch.float16), device_map={"": 0})
    model.gradient_checkpointing_enable(gradient_checkpointing_kwargs={"use_reentrant": False})
    model.enable_input_require_grads()
    model = get_peft_model(model, LoraConfig(
        r=16, lora_alpha=32, lora_dropout=0.0, task_type="CAUSAL_LM",
        target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "gate_proj", "up_proj", "down_proj"]))
    return model, tok


def scorer_fn(model, tok):
    import torch
    yes, no = tok.convert_tokens_to_ids("yes"), tok.convert_tokens_to_ids("no")
    prefix = tok.encode(s2.PREFIX, add_special_tokens=False)
    suffix = tok.encode(s2.SUFFIX, add_special_tokens=False)

    def logit_scores(question, docs):  # yes-no 로짓 차이 (기울기 유지)
        texts = [f"<Instruct>: {s2.INSTRUCT}\n<Query>: {question}\n<Document>: {d}" for d in docs]
        ids = tok(texts, padding=False, truncation=True, return_attention_mask=False, add_special_tokens=False,
                  max_length=900 - len(prefix) - len(suffix))["input_ids"]
        batch = tok.pad({"input_ids": [prefix + x + suffix for x in ids]}, padding=True, return_tensors="pt").to("cuda")
        with torch.autocast("cuda", dtype=torch.float16):
            logits = model(**batch, logits_to_keep=1).logits[:, -1, :]
        return (logits[:, yes] - logits[:, no]).float()
    return logit_scores


def val_mrr(model, fn, val):
    import torch
    model.eval()
    ranks = []
    with torch.no_grad():
        for question, pos, neg, _ in val:
            cands = pos + neg  # 후보 전체에서 정답 후보의 순위
            s = torch.cat([fn(question, [lc.scored_text(c) for c in cands[i:i + 4]]) for i in range(0, len(cands), 4)])
            order = s.argsort(descending=True).tolist()
            first = next((r for r, n in enumerate(order, 1) if n < len(pos)), None)
            ranks.append(first if first and first <= 5 else None)
    model.train()
    return sum(1 / r for r in ranks if r) / len(ranks)


def main(mode="smoke", extra26="0"):
    import torch
    rng = random.Random(SEED)
    torch.manual_seed(SEED)
    groups = build_groups(int(extra26))
    train = [g for g in groups if g[3] == "train"]
    val = [g for g in groups if g[3] == "val"]
    model, tok = load_model()
    model.print_trainable_parameters()
    fn = scorer_fn(model, tok)
    params = [p for p in model.parameters() if p.requires_grad]
    opt = torch.optim.AdamW(params, lr=LR, weight_decay=0.0)
    scaler = torch.amp.GradScaler()
    model.train()
    rng.shuffle(train)
    total = 6 if mode == "smoke" else len(train)
    steps = max(1, total // ACCUM)
    sched = torch.optim.lr_scheduler.LambdaLR(
        opt, lambda s: min(1.0, (s + 1) / max(1, 0.1 * steps)) * max(0.05, (steps - s) / steps))
    log, start = [], time.perf_counter()
    for n, (question, pos, neg, _) in enumerate(train[:total], 1):
        docs = [rng.choice(pos)] + rng.sample(neg, NEG)
        texts = [lc.scored_text(c) for c in docs]
        with torch.no_grad():  # 1) 점수만 먼저 계산 -> softmax 기울기 계수 (p_i - 정답 표시)
            s = fn(question, texts)
            p = torch.softmax(s, dim=0)
            coef = p.clone()
            coef[0] -= 1.0
            loss = -torch.log(p[0].clamp_min(1e-9))
        for i, text in enumerate(texts):  # 2) 후보 한 개씩 기울기 계산(메모리 절약, 결과는 그룹 전체 역전파와 같음)
            si = fn(question, [text])[0]
            scaler.scale(si * coef[i].item() / ACCUM).backward()
        log.append(loss.item())
        if n % ACCUM == 0 or n == total:
            scaler.unscale_(opt)
            torch.nn.utils.clip_grad_norm_(params, 1.0)
            scaler.step(opt)
            scaler.update()
            opt.zero_grad(set_to_none=True)
            sched.step()
        if n % 20 == 0 or mode == "smoke":
            spent = time.perf_counter() - start
            print(f"그룹 {n}/{total} loss {sum(log[-20:]) / len(log[-20:]):.3f} | {spent / n:.1f}초/그룹 | "
                  f"최대 메모리 {torch.cuda.max_memory_allocated() / 1e9:.2f}GB | 예상 총 {spent / n * total / 60:.0f}분", flush=True)
    if mode == "smoke":
        t = time.perf_counter()
        val_mrr(model, fn, val[:3])
        print(f"검증 속도: {(time.perf_counter() - t) / 3:.1f}초/문항(후보 20개)", flush=True)
        return
    print("검증 MRR@5(상위 20 이내 재정렬):", round(val_mrr(model, fn, val), 4), flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    model.save_pretrained(str(OUT))
    (EVAL / "runs" / "train_qlora_log.json").write_text(json.dumps({"loss": log, "groups": len(train)}), encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:])
