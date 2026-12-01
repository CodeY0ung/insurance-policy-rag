"""실습 1: PDF 파서 3종 비교 (pymupdf4llm / Docling / MarkItDown).

실행 (프로젝트 루트에서):
    .venv\\Scripts\\python.exe -I lab\\pdf_parser_compare.py

조건: CPU만, VLM·OCR 없음. 랜덤 페이지는 seed 고정.
"""
import base64
import io
import json
import random
import sys
import time
from pathlib import Path

import pymupdf
import pymupdf4llm
from docling.datamodel.accelerator_options import AcceleratorDevice, AcceleratorOptions
from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import PdfPipelineOptions
from docling.document_converter import DocumentConverter, PdfFormatOption
from markitdown import MarkItDown, StreamInfo

SEED = 42
MUST_PAGES = [38, 78]
TOTAL_PAGES = 10
LAB = Path(__file__).resolve().parent
PDF = LAB / "data" / "policy.pdf"
OUT_HTML = LAB / "pdf_parser_compare.html"
OUT_JSON = LAB / "pdf_parser_compare.json"


def pick_pages(page_count):
    others = [p for p in range(1, page_count + 1) if p not in MUST_PAGES]
    chosen = random.Random(SEED).sample(others, TOTAL_PAGES - len(MUST_PAGES))
    return sorted(MUST_PAGES + chosen)


def make_parsers(doc):
    options = PdfPipelineOptions(
        do_ocr=False,
        accelerator_options=AcceleratorOptions(device=AcceleratorDevice.CPU),
    )
    docling = DocumentConverter(
        format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)}
    )
    markitdown = MarkItDown()

    def run_pymupdf4llm(page):
        return pymupdf4llm.to_markdown(str(PDF), pages=[page - 1], use_ocr=False)

    def run_docling(page):
        result = docling.convert(PDF, page_range=(page, page))
        return result.document.export_to_markdown()

    def run_markitdown(page):
        # MarkItDown은 페이지 선택 기능이 없어 한 쪽짜리 PDF를 만들어 넘긴다
        single = pymupdf.open()
        single.insert_pdf(doc, from_page=page - 1, to_page=page - 1)
        stream = io.BytesIO(single.tobytes())
        single.close()
        return markitdown.convert_stream(stream, stream_info=StreamInfo(extension=".pdf")).text_content

    return {"pymupdf4llm": run_pymupdf4llm, "Docling": run_docling, "MarkItDown": run_markitdown}


def timed(function, page):
    start = time.perf_counter()
    text = function(page)
    return text, time.perf_counter() - start


def convert_all():
    doc = pymupdf.open(PDF)
    pages = pick_pages(doc.page_count)
    parsers = make_parsers(doc)

    warmup = {}
    for name, function in parsers.items():
        _, warmup[name] = timed(function, 1)
        print(f"준비(1쪽 첫 변환) {name}: {warmup[name]:.1f}초", flush=True)

    records = []
    for page in pages:
        image = doc[page - 1].get_pixmap(dpi=110).tobytes("png")
        record = {"page": page, "image": base64.b64encode(image).decode(), "results": {}}
        for name, function in parsers.items():
            text, seconds = timed(function, page)
            record["results"][name] = {"text": text, "seconds": seconds, "chars": len(text)}
        summary = " | ".join(
            f"{n} {r['seconds']:.2f}초 {r['chars']}자" for n, r in record["results"].items()
        )
        print(f"p.{page}: {summary}", flush=True)
        records.append(record)
    return {"seed": SEED, "page_count": doc.page_count, "warmup": warmup, "pages": records}


HTML = """<!doctype html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>PDF 파서 3종 비교</title>
<style>
 body{margin:0;font-family:"Malgun Gothic",sans-serif;background:#f4f5f7;color:#1c1e21}
 header{display:flex;gap:10px;align-items:center;flex-wrap:wrap;padding:10px 16px;background:#fff;border-bottom:1px solid #ddd}
 button,input{font:inherit;padding:4px 10px}
 input{width:70px}
 #stats{font-size:13px;color:#555}
 main{display:grid;grid-template-columns:1.2fr 1fr 1fr 1fr;gap:8px;padding:8px;height:calc(100vh - 100px)}
 section{background:#fff;border:1px solid #ddd;border-radius:6px;overflow:auto;min-width:0}
 h2{position:sticky;top:0;margin:0;padding:8px 10px;font-size:14px;background:#fff;border-bottom:1px solid #eee}
 h2 small{display:block;font-weight:normal;color:#666}
 pre{margin:0;padding:10px;white-space:pre-wrap;word-break:break-all;font-size:12px;line-height:1.5}
 img{width:100%;display:block}
</style></head><body>
<header>
 <button id="prev">◀ 이전</button>
 <label>쪽 <input id="page" type="number"></label>
 <button id="next">다음 ▶</button>
 <strong id="position"></strong>
 <span id="message"></span>
 <div id="stats"></div>
</header>
<main id="main"></main>
<script>
const data = __DATA__;
const pages = data.pages;
const names = Object.keys(pages[0].results);
let index = 0;
const $ = id => document.getElementById(id);
function column(title, sub) {
  const s = document.createElement("section"), h = document.createElement("h2");
  h.textContent = title;
  if (sub) { const m = document.createElement("small"); m.textContent = sub; h.appendChild(m); }
  s.appendChild(h); $("main").appendChild(s); return s;
}
function show() {
  const p = pages[index];
  $("main").innerHTML = "";
  const img = document.createElement("img");
  img.src = "data:image/png;base64," + p.image; img.alt = "원본 " + p.page + "쪽";
  column("원본 p." + p.page).appendChild(img);
  for (const n of names) {
    const r = p.results[n], pre = document.createElement("pre");
    pre.textContent = r.text || "(결과 없음)";
    column(n, r.seconds.toFixed(2) + "초 · " + r.chars.toLocaleString() + "자").appendChild(pre);
  }
  $("page").value = p.page;
  $("position").textContent = (index + 1) + " / " + pages.length + " (전체 " + data.page_count + "쪽 중)";
  $("message").textContent = "";
}
function go(i) { index = Math.max(0, Math.min(pages.length - 1, i)); show(); }
$("prev").onclick = () => go(index - 1);
$("next").onclick = () => go(index + 1);
$("page").onchange = e => {
  const i = pages.findIndex(p => p.page === Number(e.target.value));
  if (i >= 0) go(i);
  else $("message").textContent = "변환한 쪽: " + pages.map(p => p.page).join(", ");
};
$("stats").textContent = "평균(10쪽): " + names.map(n => {
  const t = pages.reduce((a, p) => a + p.results[n].seconds, 0) / pages.length;
  const c = pages.reduce((a, p) => a + p.results[n].chars, 0) / pages.length;
  return n + " " + t.toFixed(2) + "초, " + Math.round(c) + "자, 첫 변환 " + data.warmup[n].toFixed(1) + "초";
}).join("  |  ");
show();
</script></body></html>
"""


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    if not PDF.exists():
        sys.exit(f"{PDF} 가 없습니다. https://rag-contest.asmr-cove.workers.dev/files/policy.pdf 에서 받으세요.")
    data = convert_all()
    OUT_JSON.write_text(
        json.dumps(
            {**data, "pages": [{k: v for k, v in p.items() if k != "image"} for p in data["pages"]]},
            ensure_ascii=False,
            indent=1,
        ),
        encoding="utf-8",
    )
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    OUT_HTML.write_text(HTML.replace("__DATA__", payload), encoding="utf-8")
    print(f"저장: {OUT_HTML}")


if __name__ == "__main__":
    main()
