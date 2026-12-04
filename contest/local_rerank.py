"""온프레미스 재정렬: Qwen3-Reranker-4B(4비트) + QLoRA 어댑터(Run 28)가 후보 20개를 읽고 순서를 다시 정한다. Claude(Opus) 대체.

  - 외부 전송 없음. 모델·어댑터는 로컬 파일만 쓴다(HF_HUB_OFFLINE=1).
  - 입력 글은 학습·평가와 같은 형식: "[경로 머리말]\n원문" (eval/local_common.scored_text).
  - 점수 = yes 로짓 - no 로짓. 점수가 같으면 앞선 순서(= nano 순서)를 유지한다.
"""
import hashlib
import json
import sys
from pathlib import Path

CONTEST = Path(__file__).resolve().parent
EVAL = CONTEST.parent / "eval"
ADAPTER = EVAL / "runs" / "qlora_rr"
CACHE_PATH = CONTEST / "cache" / "qlora_rerank_scores.json"
TOP = 20

_state = {}


def _load():
    if "fn" in _state:
        return _state["fn"]
    sys.path.insert(0, str(EVAL))
    import torch
    import local_stage2 as s2
    from peft import PeftModel
    from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
    path = s2.snapshot()
    tok = AutoTokenizer.from_pretrained(path, padding_side="left")
    base = AutoModelForCausalLM.from_pretrained(path, quantization_config=BitsAndBytesConfig(
        load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=torch.float16), device_map={"": 0})
    model = PeftModel.from_pretrained(base, str(ADAPTER)).eval()
    yes, no = tok.convert_tokens_to_ids("yes"), tok.convert_tokens_to_ids("no")
    prefix = tok.encode(s2.PREFIX, add_special_tokens=False)
    suffix = tok.encode(s2.SUFFIX, add_special_tokens=False)

    def fn(question, docs):
        texts = [f"<Instruct>: {s2.INSTRUCT}\n<Query>: {question}\n<Document>: {d}" for d in docs]
        ids = tok(texts, padding=False, truncation=True, return_attention_mask=False, add_special_tokens=False,
                  max_length=900 - len(prefix) - len(suffix))["input_ids"]
        batch = tok.pad({"input_ids": [prefix + x + suffix for x in ids]}, padding=True, return_tensors="pt").to("cuda")
        with torch.no_grad(), torch.autocast("cuda", dtype=torch.float16):
            logits = model(**batch, logits_to_keep=1).logits[:, -1, :]
        return (logits[:, yes] - logits[:, no]).float().tolist()

    _state["fn"] = fn
    _state["model"] = model
    return fn


def unload():
    """GPU 메모리를 비운다(답변 모델과 번갈아 쓰기 위해). 다음 호출 때 다시 불러온다."""
    import gc
    import torch
    _state.clear()
    gc.collect()
    torch.cuda.empty_cache()


def reorder(query, found, k=5, cache=None):
    """found: 검색 결과 창(dict: text, scored, ...) 목록(상위 20). 점수 내림차순으로 정렬해 k개를 돌려준다."""
    fn = _load()
    cache = {} if cache is None else cache
    texts = [w["scored"].split("\n", 1)[0] + "\n" + w["text"] for w in found]
    keys = [hashlib.sha1(f"{query}\x00{t}".encode("utf-8")).hexdigest() for t in texts]
    todo = [(key, t) for key, t in zip(keys, texts) if key not in cache]
    for first in range(0, len(todo), 4):
        part = todo[first:first + 4]
        for (key, _), score in zip(part, fn(query, [t for _, t in part])):
            cache[key] = score
    order = sorted(range(len(found)), key=lambda n: (-cache[keys[n]], n))
    return [found[n] for n in order][:k]


def disk_cache():
    return json.loads(CACHE_PATH.read_text(encoding="utf-8")) if CACHE_PATH.exists() else {}


def save_cache(cache):
    CACHE_PATH.parent.mkdir(exist_ok=True)
    CACHE_PATH.write_text(json.dumps(cache), encoding="utf-8")
