"""v0 선정 근거 점검 -> v0_check.json

1) 줄 잇기 단서가 출력에 남는가 (10쪽, 11개 파서 중 본문이 있는 것 + OpenDataLoader 줄바꿈 유지 옵션)
2) 294쪽 전체 실행: PyMuPDF, pypdf, pypdfium2

실행: .venv\\Scripts\\python.exe -I -X utf8 lab\\parsers\\v0_check.py
"""
import json
import re
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

import pymupdf

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import metrics  # noqa: E402

PDF = HERE.parent / "data" / "policy.pdf"


def classify(text, pairs):
    """done: 이미 정답 / clue: 줄바꿈으로 남았고 줄 끝 공백 유무가 맞음 / wrong: 단서가 틀리거나 사라짐"""
    out = metrics.normalize(text)
    result = Counter()
    for pair in pairs:
        match = re.search(metrics.pair_pattern(pair), out)
        if not match:
            result["missing"] += 1
            continue
        gap = match.group(1)
        kind = "mid" if pair["mid_word"] else "boundary"
        spaced = bool(gap.replace("\n", ""))
        if "\n" in gap:
            state = "clue" if spaced != pair["mid_word"] else "wrong"
        else:
            state = "done" if spaced != pair["mid_word"] else "wrong"
        result[f"{kind}_{state}"] += 1
    return dict(result)


def run_odl_keep(pages):
    import opendataloader_pdf

    with tempfile.TemporaryDirectory() as folder:
        opendataloader_pdf.convert([str(HERE / "pages" / f"p{p:03d}.pdf") for p in pages], output_dir=folder,
                                   format="markdown", quiet=True, image_output="off", keep_line_breaks=True)
        return {p: (Path(folder) / f"p{p:03d}.md").read_text(encoding="utf-8") for p in pages}


def full_run():
    import pypdfium2
    from pypdf import PdfReader

    openers = {
        "PyMuPDF": lambda: (lambda d: lambda i: d[i].get_text("text"))(pymupdf.open(PDF)),
        "pypdf": lambda: (lambda d: lambda i: d.pages[i].extract_text())(PdfReader(PDF)),
        "pypdfium2": lambda: (lambda d: lambda i: d[i].get_textpage().get_text_range())(pypdfium2.PdfDocument(PDF)),
    }
    doc = pymupdf.open(PDF)
    count = len(doc)
    gold = [metrics.gold_pairs(doc[i]) for i in range(count)]
    report, texts = {}, {}
    for name, opener in openers.items():
        start = time.perf_counter()
        read = opener()
        out, errors = [], []
        for i in range(count):
            try:
                out.append(read(i) or "")
            except Exception as error:
                out.append("")
                errors.append([i + 1, repr(error)])
        seconds = time.perf_counter() - start
        total = Counter()
        for i in range(count):
            total.update(classify(out[i], gold[i]))
        texts[name] = out
        report[name] = {"seconds": seconds, "errors": errors, "blank_pages": sum(not t.strip() for t in out),
                        "clue": dict(total)}
    base = [Counter("".join(t.split())) for t in texts["PyMuPDF"]]
    for name in ("pypdf", "pypdfium2"):
        diff = [i + 1 for i, t in enumerate(texts[name]) if Counter("".join(t.split())) != base[i]]
        report[name]["pages_with_different_chars"] = len(diff)
        report[name]["different_pages_sample"] = diff[:10]
    return {"pages": count, "gold_mid": sum(q["mid_word"] for g in gold for q in g),
            "gold_boundary": sum(not q["mid_word"] for g in gold for q in g), "parsers": report}


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    data = json.loads((HERE / "results.json").read_text(encoding="utf-8"))
    pages = data["pages"]
    doc = pymupdf.open(PDF)
    gold = {p: metrics.gold_pairs(doc[p - 1]) for p in pages}
    outputs = {name: {p: r["pages"].get(str(p), {}).get("text") for p in pages}
               for name, r in data["results"].items()}
    outputs["OpenDataLoader (줄바꿈 유지)"] = run_odl_keep(pages)
    ten = {}
    for name, texts in outputs.items():
        if not any(texts.values()):
            continue
        total = Counter()
        for p in pages:
            total.update(classify(texts[p] or "", gold[p]))
        ten[name] = dict(total)
        print(name, ten[name])
    full = full_run()
    print(json.dumps(full, ensure_ascii=False, indent=1))
    (HERE / "v0_check.json").write_text(json.dumps({"ten_pages": ten, "full": full}, ensure_ascii=False, indent=1),
                                        encoding="utf-8")


if __name__ == "__main__":
    main()
