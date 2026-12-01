"""로컬 PDF 파서 11종을 같은 10쪽에 실행해 results.json 으로 저장한다.

실행 (프로젝트 루트에서):
    .venv\\Scripts\\python.exe -I -X utf8 lab\\parsers\\run_all.py

원칙: 각 파서의 기본 설정을 쓴다. 단 OCR·VLM 은 끄고 CPU 만 쓴다.
"""
import importlib.metadata as metadata
import inspect
import io
import json
import subprocess
import tempfile
import time
import traceback
from pathlib import Path

import pymupdf

HERE = Path(__file__).resolve().parent
LAB = HERE.parent
PDF = LAB / "data" / "policy.pdf"
SINGLE = HERE / "pages"
OUT = HERE / "results.json"
PAGES = [13, 38, 54, 59, 73, 78, 117, 128, 143, 282]  # 실습 1과 같은 쪽 (seed=42)
WARMUP_PAGE = 1


def single_page_path(page):
    path = SINGLE / f"p{page:03d}.pdf"
    if not path.exists():
        source = pymupdf.open(PDF)
        target = pymupdf.open()
        target.insert_pdf(source, from_page=page - 1, to_page=page - 1)
        target.save(path)
    return path


# 각 setup 함수는 "쪽 번호 -> (본문, 표 HTML 목록)" 함수를 돌려준다.
def setup_pymupdf():
    doc = pymupdf.open(PDF)

    def run(page):
        p = doc[page - 1]
        text = p.get_text("text")
        tables = [t.to_html() for t in p.find_tables(refine=True).tables]
        return text, tables

    return run


def setup_pdfplumber():
    import pdfplumber

    pdf = pdfplumber.open(PDF)

    def run(page):
        p = pdf.pages[page - 1]
        text = p.extract_text() or ""
        tables = [rows_to_html(t) for t in p.extract_tables()]
        return text, tables

    return run


def setup_pypdfium2():
    import pypdfium2

    doc = pypdfium2.PdfDocument(PDF)

    def run(page):
        return doc[page - 1].get_textpage().get_text_range(), []

    return run


def setup_pdfminer():
    from pdfminer.high_level import extract_text

    def run(page):
        return extract_text(PDF, page_numbers=[page - 1]), []

    return run


def setup_pypdf():
    from pypdf import PdfReader

    reader = PdfReader(PDF)

    def run(page):
        return reader.pages[page - 1].extract_text(), []

    return run


def setup_pymupdf4llm():
    import pymupdf4llm

    def run(page):
        return pymupdf4llm.to_markdown(str(PDF), pages=[page - 1], use_ocr=False), []

    return run


def setup_markitdown():
    from markitdown import MarkItDown, StreamInfo

    converter = MarkItDown()

    def run(page):
        stream = io.BytesIO(single_page_path(page).read_bytes())
        return converter.convert_stream(stream, stream_info=StreamInfo(extension=".pdf")).text_content, []

    return run


def setup_docling():
    from docling.datamodel.accelerator_options import AcceleratorDevice, AcceleratorOptions
    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption

    options = PdfPipelineOptions(
        do_ocr=False, accelerator_options=AcceleratorOptions(device=AcceleratorDevice.CPU)
    )
    converter = DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)})

    def run(page):
        document = converter.convert(PDF, page_range=(page, page)).document
        return document.export_to_markdown(), [t.export_to_html(doc=document) for t in document.tables]

    return run


def setup_camelot():
    import camelot

    def run(page):
        found = camelot.read_pdf(str(PDF), pages=str(page), flavor="lattice")
        return None, [t.df.to_html(index=False, header=False) for t in found]

    return run


def rows_to_html(rows):
    from html import escape

    body = "".join(
        "<tr>" + "".join(f"<td>{escape(c or '').replace(chr(10), '<br>')}</td>" for c in row) + "</tr>"
        for row in rows
    )
    return f"<table>{body}</table>"


PYTHON_PARSERS = {
    "PyMuPDF": (setup_pymupdf, "pymupdf", "본문 get_text + 표 find_tables(refine=True)"),
    "pdfplumber": (setup_pdfplumber, "pdfplumber", "본문 extract_text + 표 extract_tables, 기본값"),
    "pypdfium2": (setup_pypdfium2, "pypdfium2", "get_text_range, 표 기능 없음"),
    "pdfminer.six": (setup_pdfminer, "pdfminer.six", "extract_text 기본값, 표 기능 없음"),
    "pypdf": (setup_pypdf, "pypdf", "extract_text 기본값, 표 기능 없음"),
    "pymupdf4llm": (setup_pymupdf4llm, "pymupdf4llm", "to_markdown, use_ocr=False"),
    "MarkItDown": (setup_markitdown, "markitdown", "한 쪽짜리 PDF 입력, 기본값"),
    "Docling": (setup_docling, "docling", "do_ocr=False, CPU"),
    "Camelot": (setup_camelot, "camelot-py", "표 전용, flavor=lattice"),
}


def run_python_parser(setup):
    started = time.perf_counter()
    run = setup()
    run(WARMUP_PAGE)
    warmup = time.perf_counter() - started
    pages = {}
    for page in PAGES:
        start = time.perf_counter()
        try:
            text, tables = run(page)
            pages[page] = {"text": text, "tables": tables, "seconds": time.perf_counter() - start}
        except Exception:
            pages[page] = {"text": None, "tables": [], "seconds": None, "error": traceback.format_exc()}
    return {"warmup": warmup, "pages": pages}


def run_opendataloader():
    import opendataloader_pdf

    with tempfile.TemporaryDirectory() as folder:
        inputs = [str(single_page_path(p)) for p in PAGES]
        start = time.perf_counter()
        opendataloader_pdf.convert(inputs, output_dir=folder, format="markdown", quiet=True, image_output="off")
        total = time.perf_counter() - start
        pages = {
            p: {"text": (Path(folder) / f"p{p:03d}.md").read_text(encoding="utf-8"), "tables": [],
                "seconds": total / len(PAGES)}
            for p in PAGES
        }
    return {"warmup": None, "pages": pages, "time_note": f"10쪽 일괄 {total:.1f}초(Java 시작 포함)의 평균"}


def run_kordoc():
    paths = {str(p): str(single_page_path(p)) for p in PAGES}
    done = subprocess.run(
        ["node", str(HERE / "node" / "run_kordoc.mjs")],
        input=json.dumps(paths).encode(), capture_output=True, timeout=600, cwd=HERE / "node",
    )
    if done.returncode != 0:
        raise RuntimeError(done.stderr.decode("utf-8", "replace")[-2000:])
    out = json.loads(done.stdout.decode("utf-8").split("\n@@JSON@@\n")[-1])
    return {"warmup": None, "pages": {int(k): v for k, v in out.items()}}


def code_of(function):
    return inspect.getsource(function)


def main():
    SINGLE.mkdir(exist_ok=True)
    results = {}
    jobs = [(n, lambda s=s: run_python_parser(s), metadata.version(pkg), note, code_of(s))
            for n, (s, pkg, note) in PYTHON_PARSERS.items()]
    kordoc_version = json.loads((HERE / "node" / "node_modules" / "kordoc" / "package.json").read_text(encoding="utf-8"))["version"]
    jobs.append(("OpenDataLoader", run_opendataloader, metadata.version("opendataloader-pdf"),
                 "로컬 모드, 기본값(머리말·꼬리말 제거, 줄바꿈 유지 안 함)", code_of(run_opendataloader)))
    jobs.append(("kordoc", run_kordoc, kordoc_version, "ocr=false, 나머지 기본값",
                 (HERE / "node" / "run_kordoc.mjs").read_text(encoding="utf-8")))

    for name, job, version, note, code in jobs:
        try:
            result = job()
        except Exception:
            result = {"warmup": None, "pages": {}, "error": traceback.format_exc()}
        results[name] = {"version": version, "settings": note, "code": code, **result}
        times = [p["seconds"] for p in result["pages"].values() if p.get("seconds") is not None]
        errors = sum(1 for p in result["pages"].values() if p.get("error"))
        if result.get("error"):
            print(f"{name}: 실행 실패\n{result['error'][-800:]}", flush=True)
        else:
            average = sum(times) / len(times) if times else float("nan")
            print(f"{name} {version}: 성공 {len(times)}쪽, 오류 {errors}쪽, 평균 {average:.3f}초", flush=True)
            for page, value in result["pages"].items():
                if value.get("error"):
                    print(f"  p.{page}: {value['error'].strip().splitlines()[-1]}")
                    break
        OUT.write_text(json.dumps({"pages": PAGES, "results": results}, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
