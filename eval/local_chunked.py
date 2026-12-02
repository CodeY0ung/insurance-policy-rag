"""Run 23: 프롬프트를 청크로 나눠 넣고 마지막 위치 출력만 계산하는 그리디 생성 (메모리 폭증 방지).
  HF_HUB_OFFLINE=1 .venv-gpu\Scripts\python.exe -I -X utf8 eval\local_chunked.py speed   # 속도·메모리·동일성 점검
  HF_HUB_OFFLINE=1 .venv-gpu\Scripts\python.exe -I -X utf8 eval\local_chunked.py rank 10 0 v4   # 품질 시험(후보 수, 글자 수 0=전체, 평가셋)
generate_chunked는 다른 스크립트에서 가져다 쓴다. 대회 질문 파일은 읽지 않는다.
"""
import hashlib
import json
import sys
import time
from pathlib import Path

EVAL = Path(__file__).resolve().parent
sys.path.insert(0, str(EVAL))
import local_common as lc  # noqa: E402
import llm_rerank  # noqa: E402
from local_stage3 import EXTRA, REPO, REVISION, parse  # noqa: E402

CHUNK = 512


def load_model():
    import torch
    from huggingface_hub import snapshot_download
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
    path = snapshot_download(REPO, revision=REVISION, local_files_only=True)
    tokenizer = AutoTokenizer.from_pretrained(path)
    model = AutoModelForCausalLM.from_pretrained(
        path, quantization_config=BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4",
                                                     bnb_4bit_compute_dtype=torch.float16), device_map={"": 0}).eval()
    return model, tokenizer


def generate_chunked(model, tokenizer, input_ids, max_new=80, chunk=CHUNK):
    """그리디. 입력을 chunk 토큰씩 나눠 캐시에 쌓고(마지막 위치 출력만 계산), 이어서 한 토큰씩 생성한다."""
    import torch
    from transformers import DynamicCache
    cache = DynamicCache()
    ids = input_ids[0]
    out = []
    with torch.no_grad():
        for start in range(0, len(ids), chunk):
            piece = ids[start:start + chunk].unsqueeze(0)
            result = model(input_ids=piece, past_key_values=cache, use_cache=True, logits_to_keep=1)
            cache = result.past_key_values
        eos = {tokenizer.eos_token_id, tokenizer.convert_tokens_to_ids("<|im_end|>")}
        token = result.logits[:, -1, :].argmax(-1)
        for _ in range(max_new):
            if int(token) in eos:
                break
            out.append(int(token))
            result = model(input_ids=token.unsqueeze(0), past_key_values=cache, use_cache=True, logits_to_keep=1)
            cache = result.past_key_values
            token = result.logits[:, -1, :].argmax(-1)
    return tokenizer.decode(out, skip_special_tokens=True)


def build(tokenizer, row, top, cut):
    cs = [{**c, "text": c["text"][:cut] if cut else c["text"]} for c in row["candidates"][:top]]
    prompt = llm_rerank.prompt_of({"id": row["id"], "question": row["question"], "candidates": cs}) + EXTRA
    text = tokenizer.apply_chat_template([{"role": "system", "content": llm_rerank.SYSTEM},
                                          {"role": "user", "content": prompt}], tokenize=False,
                                         add_generation_prompt=True)
    return prompt, tokenizer(text, return_tensors="pt").to("cuda")


def speed():
    import torch
    model, tokenizer = load_model()
    cands, _ = lc.load()
    rows = cands["v4"][:3]
    result = []
    for label, top, cut in (("후보8 250자 동일성", 8, 250), ("후보10 전체", 10, 0)):
        for row in rows:
            _, batch = build(tokenizer, row, top, cut)
            torch.cuda.reset_peak_memory_stats(); torch.cuda.synchronize(); t0 = time.perf_counter()
            reply = generate_chunked(model, tokenizer, batch["input_ids"])
            torch.cuda.synchronize(); sec = time.perf_counter() - t0
            r = {"설정": label, "id": row["id"], "입력 토큰": int(batch["input_ids"].shape[1]), "초": round(sec, 1),
                 "최고 메모리 GB": round(torch.cuda.max_memory_allocated() / 1e9, 2), "순서": parse(reply, top)}
            if cut:  # 기존 generate와 같은 출력인지 확인
                with torch.no_grad():
                    ref = model.generate(**batch, max_new_tokens=80, do_sample=False)
                same = parse(tokenizer.decode(ref[0, batch["input_ids"].shape[1]:], skip_special_tokens=True), top)
                r["기존과 같음"] = same == r["순서"]
            result.append(r)
            print(json.dumps(r, ensure_ascii=False), flush=True)
            (EVAL / "runs" / "local_chunked_speed.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")


def rank(top="10", cut="0", sets="v4"):
    top, cut, sets = int(top), int(cut), sets.split(",")
    model, tokenizer = load_model()
    cache_path = lc.ROOT / "contest" / "cache" / f"local_chunked_top{top}_cut{cut}.json"
    cache = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {}
    cands, items = lc.load()
    result, start, failed = {}, time.perf_counter(), 0
    for name in sets:
        rows, base_order, llm_order = cands[name], {}, {}
        for number, row in enumerate(rows, 1):
            prompt, batch = build(tokenizer, row, top, cut)
            key = hashlib.sha1(f"{REPO}\x00{llm_rerank.SYSTEM}\x00{prompt}".encode("utf-8")).hexdigest()
            if key not in cache:
                cache[key] = parse(generate_chunked(model, tokenizer, batch["input_ids"]), top)
            order = cache[key]
            failed += order is None
            base_order[row["id"]], llm_order[row["id"]] = list(range(top)), order
            if number % 5 == 0 or number == len(rows):
                cache_path.write_text(json.dumps(cache), encoding="utf-8")
                print(f"  {name} {number}/{len(rows)} | 경과 {(time.perf_counter() - start) / 60:.1f}분, 형식 실패 {failed}", flush=True)
        small = [{**r, "candidates": r["candidates"][:top]} for r in rows]
        base = lc.ranks_for(items[name], small, base_order)
        result[name] = {"nano": lc.report("KURE-nano (기준)", name, base, base),
                        "Qwen3-4B 청크": lc.report(f"Qwen3-4B 청크(상위 {top}, 글자 {cut or '전체'})", name, base,
                                                 lc.ranks_for(items[name], small, llm_order))}
        (lc.EVAL / "runs" / f"local_chunked_top{top}_cut{cut}.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    {"speed": speed, "rank": rank}[sys.argv[1]](*sys.argv[2:])
