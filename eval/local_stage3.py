"""Run 20 3단계: Qwen3-4B-Instruct-2507(4비트)이 상위 10개 후보의 순서를 정한다 (Opus와 같은 프롬프트, 그리디).

  HF_HUB_OFFLINE=1 .venv-gpu\\Scripts\\python.exe -I -X utf8 eval\\local_stage3.py [후보 수 10] [앞 글자 수 0=전체] [평가셋 v4,image_tune,dev]
응답은 contest/cache/local_rank_qwen3_4b_top<N>.json에 저장(질문+후보 해시 -> 번호 순서), 이어하기 가능.
샘플링을 끄고(do_sample=False) 배치 1로 돌려 같은 PC에서 같은 결과가 나오게 한다.
"""
import hashlib
import json
import re
import sys
import time
from pathlib import Path

EVAL = Path(__file__).resolve().parent
sys.path.insert(0, str(EVAL))
import local_common as lc  # noqa: E402
import llm_rerank  # noqa: E402  (프롬프트 SYSTEM과 prompt_of를 그대로 쓴다)

REPO = "Qwen/Qwen3-4B-Instruct-2507"
REVISION = "cdbee75f17c01a7cc42f958dc650907174af0554"
EXTRA = "\n\n출력 형식: 다른 말 없이 JSON 한 줄만 쓴다. 예: {\"ranking\": [3, 1, 2]}"


def parse(text, n):
    match = re.search(r"\[([\d,\s]+)\]", text)
    if not match:
        return None
    order = [int(x) - 1 for x in re.findall(r"\d+", match.group(1))]
    return [x for x in dict.fromkeys(order) if 0 <= x < n] or None


def main(top="10", cut="0", sets="v4,image_tune,dev"):
    import torch
    from huggingface_hub import snapshot_download
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
    top, cut, sets = int(top), int(cut), sets.split(",")
    path = snapshot_download(REPO, revision=REVISION, local_files_only=True)
    tokenizer = AutoTokenizer.from_pretrained(path)
    model = AutoModelForCausalLM.from_pretrained(
        path, quantization_config=BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4",
                                                     bnb_4bit_compute_dtype=torch.float16), device_map={"": 0}).eval()
    print(f"모델 메모리 {torch.cuda.memory_allocated() / 1e9:.2f}GB", flush=True)
    cache_path = lc.ROOT / "contest" / "cache" / f"local_rank_qwen3_4b_top{top}_cut{cut}.json"
    cache = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {}
    cands, items = lc.load()
    result, start, failed = {}, time.perf_counter(), 0
    for name in sets:
        rows, base_order, llm_order = cands[name], {}, {}
        for number, row in enumerate(rows, 1):
            shown = {"id": row["id"], "question": row["question"], "candidates": [{**c, "text": c["text"][:cut] if cut else c["text"]} for c in row["candidates"][:top]]}
            prompt = llm_rerank.prompt_of(shown) + EXTRA
            key = hashlib.sha1(f"{REPO}\x00{llm_rerank.SYSTEM}\x00{prompt}".encode("utf-8")).hexdigest()
            if key not in cache:
                text = tokenizer.apply_chat_template([{"role": "system", "content": llm_rerank.SYSTEM},
                                                      {"role": "user", "content": prompt}], tokenize=False,
                                                     add_generation_prompt=True)
                batch = tokenizer(text, return_tensors="pt").to("cuda")
                with torch.no_grad():
                    out = model.generate(**batch, max_new_tokens=80, do_sample=False)
                cache[key] = parse(tokenizer.decode(out[0, batch["input_ids"].shape[1]:], skip_special_tokens=True), top)
            order = cache[key]
            failed += order is None
            base_order[row["id"]], llm_order[row["id"]] = list(range(top)), order
            if number % 10 == 0 or number == len(rows):
                cache_path.write_text(json.dumps(cache), encoding="utf-8")
                spent = time.perf_counter() - start
                print(f"  {name} {number}/{len(rows)} | 경과 {spent / 60:.1f}분, 형식 실패 누계 {failed}", flush=True)
        small = [{**r, "candidates": r["candidates"][:top]} for r in rows]
        base = lc.ranks_for(items[name], small, base_order)
        result[name] = {"nano": lc.report("KURE-nano (기준, 상위 5)", name, base, base),
                        f"Qwen3-4B 재정렬(상위 {top})": lc.report(f"Qwen3-4B 재정렬(상위 {top})", name, base,
                                                              lc.ranks_for(items[name], small, llm_order))}
        (lc.EVAL / "runs" / f"local_stage3_top{top}_cut{cut}.json").write_text(json.dumps(result, ensure_ascii=False, indent=1),
                                                                    encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:])
