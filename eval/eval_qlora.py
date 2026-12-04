"""Run 28 평가: QLoRA 어댑터를 붙인 Qwen3-Reranker-4B로 v4/v3/dev의 후보 20개를 재정렬해 nano 순서와 비교한다.
  HF_HUB_OFFLINE=1 .venv-gpu\\Scripts\\python.exe -I -X utf8 eval\\eval_qlora.py [어댑터 폴더 eval/runs/qlora_rr]
점수는 contest/cache/qlora_scores.json에 저장해 이어하기 가능. 결과 eval/runs/eval_qlora.json
"""
import hashlib
import json
import sys
import time
from pathlib import Path

EVAL = Path(__file__).resolve().parent
sys.path.insert(0, str(EVAL))
import local_common as lc  # noqa: E402
import train_qlora as tq  # noqa: E402

CACHE = lc.ROOT / "contest" / "cache" / "qlora_scores.json"


def main(adapter=str(EVAL / "runs" / "qlora_rr")):
    import torch
    from peft import PeftModel
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
    path = tq.s2.snapshot()
    tok = AutoTokenizer.from_pretrained(path, padding_side="left")
    base = AutoModelForCausalLM.from_pretrained(path, quantization_config=BitsAndBytesConfig(
        load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=torch.float16), device_map={"": 0})
    model = PeftModel.from_pretrained(base, adapter).eval()
    fn = tq.scorer_fn(model, tok)
    cands, items = lc.load()
    cache = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
    result, start = {}, time.perf_counter()
    for name in ("v4", "image_tune", "dev"):
        rows, base_order, new_order = cands[name], {}, {}
        for number, row in enumerate(rows, 1):
            keys = [hashlib.sha1(f"{row['question']}\x00{lc.scored_text(c)}".encode("utf-8")).hexdigest() for c in row["candidates"]]
            todo = [(k, c) for k, c in zip(keys, row["candidates"]) if k not in cache]
            with torch.no_grad():
                for first in range(0, len(todo), 4):
                    part = todo[first:first + 4]
                    for (k, _), s in zip(part, fn(row["question"], [lc.scored_text(c) for _, c in part]).tolist()):
                        cache[k] = s
            scores = [cache[k] for k in keys]
            base_order[row["id"]] = list(range(len(keys)))
            new_order[row["id"]] = sorted(range(len(keys)), key=lambda n: (-scores[n], n))
            if number % 20 == 0 or number == len(rows):
                CACHE.write_text(json.dumps(cache), encoding="utf-8")
                print(f"  {name} {number}/{len(rows)} | 경과 {(time.perf_counter() - start) / 60:.1f}분", flush=True)
        b = lc.ranks_for(items[name], rows, base_order)
        result[name] = {"nano": lc.report("KURE-nano (기준)", name, b, b),
                        "qlora": lc.report("Qwen3-RR-4B QLoRA만", name, b, lc.ranks_for(items[name], rows, new_order))}
        (EVAL / "runs" / "eval_qlora.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:])
