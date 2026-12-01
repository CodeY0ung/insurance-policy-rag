"""파서 비교 (Run 4). 판정 기준은 docs/run_log.md의 '파서 비교' 항목에 실행 전에 적었다.

실행:  .venv\\Scripts\\python.exe -I -X utf8 eval\\parser_compare.py extract <p0|p1|p2|p3> <작업 폴더>
       .venv\\Scripts\\python.exe -I -X utf8 eval\\parser_compare.py report <작업 폴더>
후보마다 쪽별 {text, headings, rows}를 만든다.
  text     : 청킹 입력 (파서의 본문 출력 그대로, 정제 없음)
  headings : 그 파서에서 제목으로 표시한 줄 (D2 분할과 제목 검사에 사용)
  rows     : 한 줄(표는 한 행) 단위의 글 (표 사실 검사에 사용)
대회 질문과 평가셋 v2의 최종 확인용 문항은 읽지 않는다.
"""
import json
import random
import re
import statistics
import sys
import time
import unicodedata
from collections import Counter
from pathlib import Path

EVAL = Path(__file__).resolve().parent
ROOT = EVAL.parent
sys.path.insert(0, str(EVAL))
sys.path.insert(0, str(ROOT / "contest"))
sys.path.insert(0, str(ROOT / "lab"))
import scorer  # noqa: E402

PDF = ROOT / "lab" / "data" / "policy.pdf"
NAMES = {"p0": "P0 pymupdf4llm", "p1": "P1 PyMuPDF 글자층+좌표", "p2": "P2 pdfplumber", "p3": "P3 Docling"}
ARTICLE = re.compile(r"^\s*제\s*(\d+)\s*조(?:의\s*(\d+))?(?![가-힣]*\s*(?:제\s*\d+\s*항|에서|의 규정))")
MARKDOWN_HEADING = re.compile(r"^\s*#{1,6}\s+")
TAG = re.compile(r"</?[A-Za-z][^<>]{0,20}>|<!--.*?-->")
X_TOLERANCE = 1.5  # pdfplumber. 기본값 3은 단어가 붙을 위험이 있다는 조사 결과에 따라 실행 전에 정함


# ---------- 후보별 추출 ----------

def run_p0():
    import pymupdf4llm
    pages = {}
    for number, part in enumerate(pymupdf4llm.to_markdown(str(PDF), page_chunks=True, use_ocr=False), 1):
        lines = part["text"].split("\n")
        pages[number] = {"text": part["text"], "headings": [l for l in lines if MARKDOWN_HEADING.match(l)],
                         "rows": [l for l in lines if l.strip()]}
    return pages


def title_lines(lines, body_size):
    """lines: [(글, 최대 글자 크기, 굵은 글씨 여부)]. 줄 앞이 '제n조'이고 본문보다 크거나 굵으면 제목."""
    return [t for t, size, bold in lines if ARTICLE.match(t) and (bold or size >= body_size + 0.5)]


def run_p1():
    import pymupdf
    pages, sizes, raw = {}, Counter(), {}
    with pymupdf.open(PDF) as doc:
        for number, page in enumerate(doc, 1):
            lines = []
            for block in page.get_text("dict")["blocks"]:
                for line in block.get("lines", []):
                    spans = [s for s in line["spans"] if s["text"].strip()]
                    if not spans:
                        continue
                    for s in spans:
                        sizes[round(s["size"], 1)] += len(s["text"])
                    first = spans[0]
                    bold = bool(first["flags"] & 16) or re.search("bold|heavy|black", first["font"], re.I) is not None
                    lines.append(("".join(s["text"] for s in line["spans"]), max(s["size"] for s in spans), bold))
            rows = [" | ".join(" ".join((c or "").split()) for c in row)
                    for table in page.find_tables().tables for row in table.extract()]
            raw[number] = (page.get_text("text"), lines, rows)
    body = sizes.most_common(1)[0][0]
    for number, (text, lines, rows) in raw.items():
        pages[number] = {"text": text, "headings": title_lines(lines, body),
                         "rows": [l for l in text.split("\n") if l.strip()] + rows}
    return pages


def run_p2():
    import pdfplumber
    pages, sizes, raw = {}, Counter(), {}
    with pdfplumber.open(PDF) as doc:
        for number, page in enumerate(doc.pages, 1):
            lines = []
            for line in page.extract_text_lines(x_tolerance=X_TOLERANCE, strip=True, return_chars=True):
                chars = [c for c in line["chars"] if c["text"].strip()]
                if not chars:
                    continue
                for c in chars:
                    sizes[round(c["size"], 1)] += 1
                bold = re.search("bold|heavy|black", chars[0]["fontname"], re.I) is not None
                lines.append((line["text"], max(c["size"] for c in chars), bold))
            text = page.extract_text(x_tolerance=X_TOLERANCE) or ""
            rows = [" | ".join(" ".join((c or "").split()) for c in row)
                    for table in page.extract_tables({"text_x_tolerance": X_TOLERANCE}) for row in table]
            raw[number] = (text, lines, rows)
            page.close()
    body = sizes.most_common(1)[0][0]
    for number, (text, lines, rows) in raw.items():
        pages[number] = {"text": text, "headings": title_lines(lines, body),
                         "rows": [l for l in text.split("\n") if l.strip()] + rows}
    return pages


def run_p3():
    import html

    from docling.datamodel.base_models import InputFormat
    from docling.datamodel.pipeline_options import PdfPipelineOptions
    from docling.document_converter import DocumentConverter, PdfFormatOption
    options = PdfPipelineOptions(do_ocr=False)
    converter = DocumentConverter(format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)})
    result = converter.convert(PDF)
    print("변환 상태:", result.status, "| 오류", len(result.errors))
    pages = {}
    for number in sorted(result.document.pages):
        text = html.unescape(result.document.export_to_markdown(page_no=number)).replace("<!-- image -->", "")
        lines = text.split("\n")
        pages[number] = {"text": text, "headings": [l for l in lines if MARKDOWN_HEADING.match(l)],
                         "rows": [l for l in lines if l.strip()]}
    return pages


def extract(name, work):
    start = time.perf_counter()
    pages = {"p0": run_p0, "p1": run_p1, "p2": run_p2, "p3": run_p3}[name]()
    seconds = time.perf_counter() - start
    work.mkdir(parents=True, exist_ok=True)
    (work / f"{name}.json").write_text(json.dumps({"seconds": seconds, "pages": pages}, ensure_ascii=False),
                                       encoding="utf-8")
    print(f"{NAMES[name]}: {len(pages)}쪽, {seconds:.0f}초")


# ---------- 관문 1: 글 보존 ----------

FOOTER_MARKS = re.compile(r"\d{12,}|SHINHAN\s*LIFE(?:[ \t]+\d{1,3}(?!\d))?")
EDGE = 4  # 쪽의 앞뒤 몇 줄에서 바닥글을 찾는가


def drop_footer(text, page):
    """엔진마다 바닥글의 위치(앞/뒤)와 줄 모양(한 줄/여러 줄)이 달라, 모양과 무관하게 같은 것을 지운다.
    바코드와 회사명은 어디서든, 쪽 번호·상품/특약 제목 줄은 쪽의 앞뒤 EDGE줄에서만 지운다."""
    import clean
    lines = [l for l in FOOTER_MARKS.sub(" ", text).splitlines() if l.strip()]
    edge = set(range(min(EDGE, len(lines)))) | set(range(max(0, len(lines) - EDGE), len(lines)))
    return "\n".join(l for i, l in enumerate(lines) if not (i in edge and clean.is_footer(l, page, True)))


def letters(text, page):
    """바닥글을 같은 규칙으로 지운 뒤 글자·숫자만 남긴다 (서식 기호와 공백의 차이는 재지 않는다)."""
    text = drop_footer(text, page)
    text = unicodedata.normalize("NFKC", TAG.sub(" ", text))
    return "".join(c for c in text if unicodedata.category(c)[0] in "LN")


def engine_texts():
    import pdfplumber  # noqa: F401  (pdfminer와 같은 환경 확인용)
    import pymupdf
    import pypdf
    import pypdfium2
    from pdfminer.high_level import extract_text
    with pymupdf.open(PDF) as doc:
        mupdf = {i + 1: p.get_text() for i, p in enumerate(doc)}
    pdfium_doc = pypdfium2.PdfDocument(PDF)
    pdfium = {i + 1: pdfium_doc[i].get_textpage().get_text_range() for i in range(len(pdfium_doc))}
    miner = dict(enumerate(extract_text(str(PDF)).split("\f"), 1))
    other = {i + 1: p.extract_text() or "" for i, p in enumerate(pypdf.PdfReader(str(PDF)).pages)}
    return [mupdf, pdfium, miner, other]


def median_counts(counters):
    result = Counter()
    for key in set().union(*counters):
        value = statistics.median(c[key] for c in counters)
        if value >= 1:
            result[key] = int(value)
    return result


def reference(count_pages):
    engines = engine_texts()
    refs = {}
    for page in range(1, count_pages + 1):
        flats = [letters(e.get(page, ""), page) for e in engines]
        refs[page] = (median_counts([Counter(f) for f in flats]),
                      median_counts([Counter(f[i:i + 2] for i in range(len(f) - 1)) for f in flats]))
    return refs


def fidelity(pages, refs):
    lost = added = total = kept_pairs = pairs = 0
    bad = []
    for page, (chars, grams) in refs.items():
        flat = letters(pages.get(str(page), {}).get("text", ""), page)
        mine = Counter(flat)
        n = sum(chars.values())
        miss = sum((chars - mine).values())
        lost, added, total = lost + miss, added + sum((mine - chars).values()), total + n
        kept_pairs += sum((grams & Counter(flat[i:i + 2] for i in range(len(flat) - 1))).values())
        pairs += sum(grams.values())
        if n >= 50 and miss / n > 0.05:
            bad.append((page, round(miss / n, 3)))
    return {"loss": lost / total, "added": added / total, "order": kept_pairs / pairs, "bad_pages": bad}


# ---------- 관문 2: 제목, 표 ----------

def article_id(text):
    match = ARTICLE.match(re.sub(r"^\s*(?:#{1,6}\s+|[-*]\s+)?\**", "", text))
    return None if not match else match.group(1) + (f"-{match.group(2)}" if match.group(2) else "")


def printed_toc():
    """7~9쪽 인쇄 목차의 주계약 조 번호 (PDFium으로 읽음)."""
    import pypdfium2
    doc = pypdfium2.PdfDocument(PDF)
    text = "\n".join(doc[i].get_textpage().get_text_range() for i in (6, 7, 8))
    return {m.group(1) + (f"-{m.group(2)}" if m.group(2) else "")
            for m in re.finditer(r"제\s*(\d+)\s*조(?:의\s*(\d+))?", text)}


def headings(pages, toc):
    found = [article_id(h) for n in range(32, 78) for h in pages.get(str(n), {}).get("headings", [])]
    found = [f for f in found if f]
    return {"toc": len(toc), "found": len(toc & set(found)), "marked": len(found),
            "extra": sum((Counter(found) - Counter({t: 1 for t in toc})).values())}


def squash(text):
    text = unicodedata.normalize("NFKC", TAG.sub(" ", text))
    return "".join(c for c in text if unicodedata.category(c)[0] not in "ZPSC")


def table_facts(pages, facts):
    paired = present = 0
    for fact in facts:
        page = pages.get(str(fact["page"]), {})
        row, value = squash(fact["row"]), squash(fact["value"])
        lines = [squash(l) for l in page.get("rows", [])]
        whole = squash(page.get("text", "") + " ".join(page.get("rows", [])))
        present += row in whole and value in whole
        paired += any(row in l and value in l.replace(row, "", 1) for l in lines)
    return {"n": len(facts), "paired": paired, "present": present}


# ---------- 검색: D1, D2 ----------

def chunks_for(pages, structured, starts):
    from langchain_text_splitters import RecursiveCharacterTextSplitter

    import build_eval
    splitter = RecursiveCharacterTextSplitter(chunk_size=500, chunk_overlap=100)
    result = []
    for number in sorted(pages, key=int):
        page = pages[number]
        sections = [page["text"]]
        if structured:
            marks = {squash(h) for h in page["headings"] if squash(h)}
            sections, current = [], []
            for line in page["text"].split("\n"):
                if squash(line) in marks and any(l.strip() for l in current):
                    sections.append("\n".join(current))
                    current = []
                current.append(line)
            sections.append("\n".join(current))
        for section in sections:
            for piece in splitter.split_text(section):
                result.append({"page": int(number), "rider": build_eval.rider_of(int(number), starts), "text": piece})
    return result


def retrieval(chunks, items, query_vectors):
    import numpy as np

    import search
    matrix = search.embed([c["text"] for c in chunks], "passage: ")
    ranks, contained = {}, 0
    for item, vector in zip(items, query_vectors):
        order = np.argsort(-(matrix @ vector), kind="stable")[:5]
        ranks[item["id"]] = scorer.first_hit_rank(item, [chunks[i] for i in order])
        contained += any(scorer.first_hit_rank(item, [c]) for c in chunks)
    report = scorer.summarize(ranks.values())
    lengths = sorted(len(c["text"]) for c in chunks)
    return {**report, "ranks": ranks, "chunks": len(chunks), "median_chars": lengths[len(lengths) // 2],
            "contained": contained / len(items)}


def interval(values, seed=1, rounds=20000):
    rng = random.Random(seed)
    sample = sorted(sum(rng.choice(values) for _ in values) / len(values) for _ in range(rounds))
    return sample[int(rounds * 0.025)], sample[int(rounds * 0.975)]


def report(work):
    import pymupdf

    import search
    data = {n: json.loads((work / f"{n}.json").read_text(encoding="utf-8")) for n in NAMES
            if (work / f"{n}.json").exists()}
    facts = json.loads((work / "facts_checked.json").read_text(encoding="utf-8-sig"))
    items = json.loads((EVAL / "v2" / "dev.json").read_text(encoding="utf-8"))
    with pymupdf.open(PDF) as doc:
        total_pages = len(doc)
        starts = [(page, title) for level, title, page in doc.get_toc() if level == 2]
    refs, toc = reference(total_pages), printed_toc()
    queries = search.embed([i["question"] for i in items], "query: ")
    summary = {"table_fact_count": len(facts), "toc_articles": len(toc)}
    for name, content in data.items():
        pages = content["pages"]
        row = {"seconds": content["seconds"], "pages": len(pages), "fidelity": fidelity(pages, refs),
               "headings": headings(pages, toc), "tables": table_facts(pages, facts)}
        for condition, structured in (("D1", False), ("D2", True)):
            row[condition] = retrieval(chunks_for(pages, structured, starts), items, queries)
        summary[name] = row
        f, h, t = row["fidelity"], row["headings"], row["tables"]
        print(f"\n== {NAMES[name]}  ({content['seconds']:.0f}초, {len(pages)}쪽)")
        print(f"  글 보존: 누락 {f['loss']:.2%}  추가 {f['added']:.2%}  순서(2-gram) {f['order']:.2%}  "
              f"누락 5% 초과 쪽 {len(f['bad_pages'])}: {f['bad_pages'][:12]}")
        print(f"  제목: 목차 {h['toc']}개 중 {h['found']}개 표시, 조 제목으로 표시한 줄 {h['marked']} (목차 외·중복 {h['extra']})")
        print(f"  표 사실: 같은 줄에 {t['paired']}/{t['n']}  (쪽 어딘가에 있음 {t['present']})")
        for c in ("D1", "D2"):
            r = row[c]
            print(f"  {c}: MRR@5 {r['mrr@5']:.4f}  Hit@1 {r['hit@1']:.4f}  Hit@5 {r['hit@5']:.4f}  "
                  f"청크 {r['chunks']} (중앙값 {r['median_chars']}자)  정답을 담은 청크 있음 {r['contained']:.1%}")
    if "p0" in summary:
        base = summary["p0"]["D1"]["ranks"]
        score = lambda r: 1 / r if r else 0
        print("\n== P0-D1 대비 문항별 차이 (95% 구간)")
        for name in data:
            for c in ("D1", "D2"):
                ranks = summary[name][c]["ranks"]
                diff = [score(ranks[k]) - score(base[k]) for k in base]
                low, high = interval(diff)
                gained = sum(not base[k] and bool(ranks[k]) for k in base)
                dropped = sum(bool(base[k]) and not ranks[k] for k in base)
                summary[name][c]["vs_base"] = [sum(diff) / len(diff), low, high, gained, dropped]
                print(f"  {name} {c}: {sum(diff) / len(diff):+.4f}  [{low:+.4f}, {high:+.4f}]  새로 맞힘 {gained} / 새로 틀림 {dropped}")
    (EVAL / "runs" / "run004_parsers.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1),
                                                       encoding="utf-8")


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "extract":
        extract(sys.argv[2], Path(sys.argv[3]))
    elif len(sys.argv) == 3 and sys.argv[1] == "report":
        report(Path(sys.argv[2]))
    else:
        raise SystemExit("사용법: parser_compare.py extract <p0|p1|p2|p3> <폴더> | report <폴더>")
