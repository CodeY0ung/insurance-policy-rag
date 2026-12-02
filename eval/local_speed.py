"""Run 22: 온프레미스 순서 정하기 속도 진단. v4 앞 3문항으로 설정별 입력 토큰, 시간, GPU 메모리 최고치를 잰다.
  HF_HUB_OFFLINE=1 .venv-gpu\Scripts\python.exe -I -X utf8 eval\local_speed.py
결과는 eval/runs/local_speed.json. 대회 질문 파일은 읽지 않는다.
"""
import json
import sys
import time
from pathlib import Path

EVAL = Path(__file__).resolve().parent
sys.path.insert(0, str(EVAL))
import local_common as lc  # noqa: E402
import llm_rerank  # noqa: E402
from local_stage3 import EXTRA, REPO, REVISION, parse  # noqa: E402

CONFIGS = [("가 후보10 전체", 10, None), ("나 후보8 250자", 8, 250), ("다 후보5 250자", 5, 250)]


def main():
    import torch
    from huggingface_hub import snapshot_download
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
    path = snapshot_download(REPO, revision=REVISION, local_files_only=True)
    tokenizer = AutoTokenizer.from_pretrained(path)
    model = AutoModelForCausalLM.from_pretrained(
        path, quantization_config=BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4",
                                                     bnb_4bit_compute_dtype=torch.float16), device_map={"": 0}).eval()
    print("attn:", model.config._attn_implementation, "| 모델 메모리", round(torch.cuda.memory_allocated() / 1e9, 2), "GB", flush=True)
    cands, _ = lc.load()
    rows = cands["v4"][:3]
    result = []
    for label, top, cut in CONFIGS:
        for row in rows:
            cs = [{**c, "text": c["text"][:cut] if cut else c["text"]} for c in row["candidates"][:top]]
            prompt = llm_rerank.prompt_of({"id": row["id"], "question": row["question"], "candidates": cs}) + EXTRA
            text = tokenizer.apply_chat_template([{"role": "system", "content": llm_rerank.SYSTEM},
                                                  {"role": "user", "content": prompt}], tokenize=False,
                                                 add_generation_prompt=True)
            batch = tokenizer(text, return_tensors="pt").to("cuda")
            torch.cuda.reset_peak_memory_stats()
            torch.cuda.synchronize()
            t0 = time.perf_counter()
            with torch.no_grad():
                out = model.generate(**batch, max_new_tokens=60, do_sample=False)
            torch.cuda.synchronize()
            sec = time.perf_counter() - t0
            reply = tokenizer.decode(out[0, batch["input_ids"].shape[1]:], skip_special_tokens=True)
            r = {"설정": label, "id": row["id"], "입력 토큰": int(batch["input_ids"].shape[1]),
                 "생성 토큰": int(out.shape[1] - batch["input_ids"].shape[1]), "초": round(sec, 1),
                 "최고 메모리 GB": round(torch.cuda.max_memory_allocated() / 1e9, 2), "순서": parse(reply, top)}
            result.append(r)
            print(json.dumps(r, ensure_ascii=False), flush=True)
            (EVAL / "runs" / "local_speed.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
