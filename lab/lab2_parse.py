"""실습 2의 0단계: 36~45쪽을 Docling으로 파싱해 lab/md/p036.md ~ p045.md로 저장.

실행 (프로젝트 루트에서):
    .venv\\Scripts\\python.exe -I -X utf8 lab\\lab2_parse.py

조건: CPU만, VLM·OCR 없이 Docling 기본 파이프라인 (실습 1과 같은 설정).
"""
import time
from pathlib import Path

from docling.datamodel.accelerator_options import AcceleratorDevice, AcceleratorOptions
from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import PdfPipelineOptions
from docling.document_converter import DocumentConverter, PdfFormatOption

PAGES = range(36, 46)
LAB = Path(__file__).resolve().parent
PDF = LAB / "data" / "policy.pdf"
OUT = LAB / "md"


def main():
    options = PdfPipelineOptions(
        do_ocr=False,
        accelerator_options=AcceleratorOptions(device=AcceleratorDevice.CPU),
    )
    converter = DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)})
    OUT.mkdir(exist_ok=True)
    for page in PAGES:
        start = time.perf_counter()
        text = converter.convert(PDF, page_range=(page, page)).document.export_to_markdown()
        (OUT / f"p{page:03d}.md").write_text(text, encoding="utf-8")
        print(f"p.{page}: {len(text)}자, {time.perf_counter() - start:.1f}초", flush=True)


if __name__ == "__main__":
    main()
