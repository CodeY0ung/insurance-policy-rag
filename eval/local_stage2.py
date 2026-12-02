"""Run 20 2단계: Qwen3-Reranker-4B(4비트)로 상위 20개 후보를 글마다 채점한다 (yes 확률).

  HF_HUB_OFFLINE=1 .venv-gpu\\Scripts\\python.exe -I -X utf8 eval\\local_stage2.py
입력 형식은 모델 카드(README)의 것을 따른다. 점수는 contest/cache/local_scores_qwen3rr4b.json에 저장, 이어하기 가능.
"""
import hashlib
import json
import sys
import time
from pathlib import Path

EVAL = Path(__file__).resolve().parent
sys.path.insert(0, str(EVAL))
import local_common as lc  # noqa: E402

REPO = "Qwen/Qwen3-Reranker-4B"
REVISION = "22e683669bc0f0bd69640a1354a6d0aebcfeede5"
CACHE = lc.ROOT / "contest" / "cache" / "local_scores_qwen3rr4b.json"
INSTRUCT = "Given a customer's question about an insurance policy, judge whether the policy passage directly answers it"
PREFIX = ("<|im_start|>system\nJudge whether the Document meets the requirements based on the Query and the Instruct "
          "provided. Note that the answer can only be \"yes\" or \"no\".<|im_end|>\n<|im_start|>user\n")
SUFFIX = "<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n"


def snapshot():
    from huggingface_hub import snapshot_download
    return snapshot_download(REPO, revision=REVISION, local_files_only=True)


def main():
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
    path = snapshot()
    tokenizer = AutoTokenizer.from_pretrained(path, padding_side="left")
    model = AutoModelForCausalLM.from_pretrained(
        path, quantization_config=BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4",
                                                     bnb_4bit_compute_dtype=torch.float16), device_map={"": 0}).eval()
    yes, no = tokenizer.convert_tokens_to_ids("yes"), tokenizer.convert_tokens_to_ids("no")
    prefix, suffix = tokenizer.encode(PREFIX, add_special_tokens=False), tokenizer.encode(SUFFIX, add_special_tokens=False)
    print(f"모델 메모리 {torch.cuda.memory_allocated() / 1e9:.2f}GB", flush=True)

    def score(pairs):
        texts = [f"<Instruct>: {INSTRUCT}\n<Query>: {q}\n<Document>: {d}" for q, d in pairs]
        ids = tokenizer(texts, padding=False, truncation=True, return_attention_mask=False, add_special_tokens=False,
                        max_length=900 - len(prefix) - len(suffix))["input_ids"]
        batch = tokenizer.pad({"input_ids": [prefix + x + suffix for x in ids]}, padding=True, return_tensors="pt").to("cuda")
        with torch.no_grad():
            logits = model(**batch).logits[:, -1, :]
        pair = torch.stack([logits[:, no], logits[:, yes]], dim=1).float()
        return torch.log_softmax(pair, dim=1)[:, 1].exp().tolist()

    cands, items = lc.load()
    cache = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
    result, start = {}, time.perf_counter()
    for name in ("v4", "image_tune", "dev"):
        rows, base_order, only_order, mix_order = cands[name], {}, {}, {}
        for number, row in enumerate(rows, 1):
            keys = [hashlib.sha1(f"{row['question']}\x00{lc.scored_text(c)}".encode("utf-8")).hexdigest()
                    for c in row["candidates"]]
            todo = [(k, c) for k, c in zip(keys, row["candidates"]) if k not in cache]
            for first in range(0, len(todo), 4):
                part = todo[first:first + 4]
                for (k, _), s in zip(part, score([(row["question"], lc.scored_text(c)) for _, c in part])):
                    cache[k] = s
            scores = [cache[k] for k in keys]
            only = sorted(range(len(keys)), key=lambda n: (-scores[n], n))
            by = {n: r for r, n in enumerate(only)}
            base_order[row["id"]], only_order[row["id"]] = list(range(len(keys))), only
            mix_order[row["id"]] = sorted(range(len(keys)), key=lambda n: (n + by[n], n))
            if number % 10 == 0 or number == len(rows):
                CACHE.write_text(json.dumps(cache), encoding="utf-8")
                spent = time.perf_counter() - start
                print(f"  {name} {number}/{len(rows)} | 경과 {spent / 60:.1f}분", flush=True)
        base = lc.ranks_for(items[name], rows, base_order)
        result[name] = {"nano": lc.report("KURE-nano (기준, 상위 5)", name, base, base),
                        "Qwen3-RR-4B만": lc.report("Qwen3-Reranker-4B만", name, base, lc.ranks_for(items[name], rows, only_order)),
                        "순위합": lc.report("nano+Qwen3-RR-4B 순위 합", name, base, lc.ranks_for(items[name], rows, mix_order))}
        (lc.EVAL / "runs" / "local_stage2.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
