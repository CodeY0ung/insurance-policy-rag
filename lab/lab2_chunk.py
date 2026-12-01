"""실습 2: 청킹 3종 비교(chunk_compare.html)와 36~45쪽 chunks.jsonl 생성.

실행 (프로젝트 루트에서, lab2_parse.py 실행 후):
    .venv\\Scripts\\python.exe -I -X utf8 lab\\lab2_chunk.py

수업 설정: 고정 길이 200/40, 재귀 분할 200/40, 문서 구조(줄 맨 앞 '제n조').
수업 지시 외에 한 처리:
  - Docling이 넣은 '<!-- image -->' 줄을 지우고, '&lt;' 같은 HTML 표기를 원래 문자로 되돌린다.
  - 제목 줄이 '## 제n조' 형태라서, 구조 분할은 줄 앞의 마크다운 제목 기호를 허용한다.
    (지시 문구 그대로의 결과도 함께 계산해 표에 남긴다.)
"""
import base64
import html
import json
import re
import unicodedata
from bisect import bisect_right
from collections import Counter
from pathlib import Path

import pymupdf
from langchain_text_splitters import RecursiveCharacterTextSplitter

LAB = Path(__file__).resolve().parent
PDF = LAB / "data" / "policy.pdf"
MD = LAB / "md"
OUT_HTML = LAB / "chunk_compare.html"
OUT_JSONL = LAB / "chunks.jsonl"
SIZE, OVERLAP = 200, 40
PAGES = range(36, 46)
DEMO_PAGE = 38

ARTICLE = re.compile(r"(?m)^(?:#{1,6} )?(?=제\s*\d+\s*조)")
ARTICLE_LITERAL = re.compile(r"(?m)^(?=제\s*\d+\s*조)")
PART = re.compile(r"(?m)^(?:#{1,6} )?제\s*(\d+)\s*관")


def load_page(page):
    text = (MD / f"p{page:03d}.md").read_text(encoding="utf-8")
    text = text.replace("<!-- image -->", "")
    return html.unescape(text).strip()


class Document:
    """여러 쪽을 이어 붙인 글과, 글자 위치에서 쪽·관·조항을 찾는 기능."""

    def __init__(self, pages, toc):
        self.page_starts, self.pages, parts, offset = [], [], [], 0
        for page in pages:
            text = load_page(page)
            self.page_starts.append(offset)
            self.pages.append(page)
            parts.append(text)
            offset += len(text) + 1
        self.text = "\n".join(parts)

        # 관 이름은 PDF 목차에서 가져온다. 본문에 '제n관' 제목이 나오면 그 위치부터 바꾼다.
        titles = {}
        first_section = ""
        for _, title, page in toc:
            match = re.match(r"제(\d+)관", title)
            if match:
                titles.setdefault(match.group(1), title)
                if page <= pages[0]:
                    first_section = title
        self.sections = [(0, first_section)]
        self.sections += [(m.start(), titles.get(m.group(1), "")) for m in PART.finditer(self.text)]

        # 조 제목을 만나기 전의 글, 그리고 새 관이 시작된 직후의 글은 조항을 알 수 없다.
        marks = [(m.start(), self.heading(m.start())) for m in ARTICLE.finditer(self.text)]
        marks += [(m.start(), "") for m in PART.finditer(self.text)]
        self.clauses = [(0, "")] + sorted(marks)

    def heading(self, position):
        line = self.text[position:].split("\n", 1)[0]
        return re.sub(r"^#{1,6} ", "", line).strip()

    @staticmethod
    def lookup(table, position):
        return table[bisect_right([p for p, _ in table], position) - 1][1]

    def chunk(self, start, text):
        return {
            "start": start,
            "text": text,
            "page": self.pages[bisect_right(self.page_starts, start) - 1],
            "section": self.lookup(self.sections, start),
            "clause": self.lookup(self.clauses, start),
        }


def fixed_spans(text):
    spans, start = [], 0
    while start < len(text):
        spans.append((start, text[start:start + SIZE]))
        if start + SIZE >= len(text):
            break
        start += SIZE - OVERLAP
    return spans


def recursive_spans(text):
    splitter = RecursiveCharacterTextSplitter(chunk_size=SIZE, chunk_overlap=OVERLAP, add_start_index=True)
    return [(d.metadata["start_index"], d.page_content) for d in splitter.create_documents([text])]


def trimmed(start, piece):
    left = len(piece) - len(piece.lstrip())
    return start + left, piece.strip()


def structure_spans(text, pattern):
    cuts = sorted({0, len(text), *(m.start() for m in pattern.finditer(text))})
    spans = [trimmed(a, text[a:b]) for a, b in zip(cuts, cuts[1:])]
    return [(s, t) for s, t in spans if t]


def article_units(text):
    """조 제목과 관 제목에서 자른다. 관 제목만 있는 조각은 다음 조에 붙인다."""
    cuts = sorted({0, len(text), *(m.start() for m in ARTICLE.finditer(text)),
                   *(m.start() for m in PART.finditer(text))})
    units, pending = [], None
    for a, b in zip(cuts, cuts[1:]):
        piece = text[a:b].strip()
        if PART.match(piece) and "\n" not in piece:
            pending = a if pending is None else pending
            continue
        start = a if pending is None else pending
        pending = None
        if text[start:b].strip():
            units.append((trimmed(start, text[start:b]), a))
    return units


def grams(text):
    """대회 안내의 판정 절차: NFKC 정규화 -> 공백·문장부호 제거 -> 글자 2-gram. 문장부호 범위는 근사."""
    text = unicodedata.normalize("NFKC", text)
    text = "".join(c for c in text if not c.isspace() and not unicodedata.category(c).startswith("P"))
    return Counter(text[i:i + 2] for i in range(len(text) - 1))


def coverage(gold, passage):
    wanted = grams(gold)
    return sum((wanted & grams(passage)).values()) / sum(wanted.values())


def stats(chunks):
    lengths = [len(c["text"]) for c in chunks]
    mixed = sum(any(m.start() > 0 for m in ARTICLE.finditer(c["text"])) for c in chunks)
    open_end = sum(not c["text"].rstrip().endswith((".", "|")) for c in chunks)
    return {"count": len(chunks), "avg": sum(lengths) / len(lengths), "min": min(lengths), "max": max(lengths),
            "mixed": mixed, "open_end": open_end}


def demo_sentence(text):
    """38쪽에서 직접 고른 설명용 근거 문장 (대회 질문과 무관)."""
    match = re.search(r'이 계약에 있어서 "충전치료"란.*?있습니다\.', text, re.S)
    if not match:
        raise SystemExit("설명용 문장을 찾지 못했습니다.")
    return match.group(0)


def info_ratio(text):
    """공백, 표 테두리 기호(| -)를 뺀 글자의 비율."""
    return sum(not (c.isspace() or c in "|-") for c in text) / len(text)


def render(page_image, methods, literal, gold):
    esc = html.escape
    rows = []
    for name, chunks in [*methods.items(), ("참고: 지시 문구 그대로의 구조 분할", literal)]:
        s = stats(chunks)
        best = max(coverage(gold, c["text"]) for c in chunks)
        over = sum(len(c["text"]) > 500 for c in chunks)
        rows.append(f"<tr><th>{esc(name)}</th><td>{s['count']}</td><td>{s['avg']:.0f}</td><td>{s['min']} / {s['max']}</td>"
                    f"<td>{s['mixed']}</td><td>{s['open_end']}</td><td>{over}</td><td>{best:.2f}</td></tr>")
    columns = [f'<section><h2>원문 {DEMO_PAGE}쪽</h2><img alt="원문 {DEMO_PAGE}쪽" src="data:image/png;base64,{page_image}"></section>']
    for name, chunks in methods.items():
        cards = []
        for number, c in enumerate(chunks, 1):
            cards.append(f'<article><b>청크 {number}</b> <span>{len(c["text"])}자 · 근거 문장 coverage '
                         f'{coverage(gold, c["text"]):.2f}</span><dl><dt>page</dt><dd>{c["page"]}</dd>'
                         f'<dt>section</dt><dd>{esc(c["section"]) or "(없음)"}</dd><dt>clause</dt>'
                         f'<dd>{esc(c["clause"]) or "(없음)"}</dd></dl><pre>{esc(c["text"])}</pre></article>')
        columns.append(f"<section><h2>{esc(name)}</h2>{''.join(cards)}</section>")
    return TEMPLATE.replace("__ROWS__", "".join(rows)).replace("__GOLD__", esc(gold)).replace(
        "__COLUMNS__", "".join(columns))


TEMPLATE = """<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>청킹 3종 비교</title>
<style>
 body{margin:0;padding:12px 16px;font-family:"Malgun Gothic",sans-serif;background:#f4f5f7;color:#1c1e21;line-height:1.55}
 h1{font-size:20px;margin:0 0 8px} .scroll{overflow-x:auto}
 table{border-collapse:collapse;background:#fff;font-size:13px}
 th,td{border:1px solid #ddd;padding:5px 10px;text-align:left}
 main{display:grid;grid-template-columns:1.2fr 1fr 1fr 1fr;gap:8px;margin-top:12px;align-items:start}
 section{background:#fff;border:1px solid #ddd;border-radius:6px;min-width:0;height:80vh;overflow:auto}
 h2{position:sticky;top:0;margin:0;padding:8px 10px;font-size:14px;background:#fff;border-bottom:1px solid #eee}
 img{width:100%;display:block}
 article{margin:8px;border:1px solid #ccd;border-radius:6px;padding:8px;font-size:12px}
 article span{color:#555} dl{display:grid;grid-template-columns:auto 1fr;gap:0 8px;margin:4px 0;color:#345}
 dd{margin:0} pre{white-space:pre-wrap;word-break:break-all;background:#f7f8fa;padding:6px;margin:4px 0 0}
 @media (max-width:900px){main{grid-template-columns:1fr}}
</style></head><body>
<h1>청킹 3종 비교 (38쪽)</h1>
<div class="scroll"><table>
<thead><tr><th>방식</th><th>청크 수</th><th>평균 길이</th><th>최소 / 최대</th><th>다른 조 제목이 중간에 낀 청크</th>
<th>마침표·표 기호로 끝나지 않는 청크</th><th>500자 초과</th><th>설명용 문장의 최고 coverage</th></tr></thead>
<tbody>__ROWS__</tbody></table></div>
<p><b>설명용 근거 문장</b> (직접 고른 예, 대회 질문 아님): __GOLD__<br>
coverage는 대회 안내의 절차를 따라 계산한 근사값이며, 0.70 이상이면 정답 판정 기준을 넘습니다.
한 문장 하나의 결과이므로 방식의 우열을 정하는 근거가 아닙니다.</p>
<main>__COLUMNS__</main>
</body></html>
"""


def main():
    pdf = pymupdf.open(PDF)
    toc = pdf.get_toc()

    demo = Document([DEMO_PAGE], toc)
    methods = {
        "고정 길이 200/40": [demo.chunk(*s) for s in fixed_spans(demo.text)],
        "재귀 분할 200/40": [demo.chunk(*s) for s in recursive_spans(demo.text)],
        "문서 구조 (제n조)": [demo.chunk(*s) for s in structure_spans(demo.text, ARTICLE)],
    }
    literal = [demo.chunk(*s) for s in structure_spans(demo.text, ARTICLE_LITERAL)]
    gold = demo_sentence(demo.text)
    image = base64.b64encode(pdf[DEMO_PAGE - 1].get_pixmap(dpi=110).tobytes("png")).decode()
    OUT_HTML.write_text(render(image, methods, literal, gold), encoding="utf-8")

    for name, chunks in [*methods.items(), ("지시 문구 그대로", literal)]:
        best = max(coverage(gold, c["text"]) for c in chunks)
        print(name, stats(chunks), "문장 coverage", round(best, 3), "문장 글자 수", len(gold))

    full = Document(list(PAGES), toc)
    records = []
    units = article_units(full.text)
    for (start, unit), heading_at in units:
        for offset, piece in fixed_spans(unit):
            c = full.chunk(start + offset, piece)
            # 조 단위 안에서 나눴으므로 관·조항은 그 단위의 값을 쓴다.
            records.append({"chunk_id": f"c{len(records) + 1:03d}", "text": c["text"], "page": c["page"],
                            "section": full.lookup(full.sections, heading_at),
                            "clause": full.lookup(full.clauses, heading_at)})

    # 검사: 길이 제한, 식별자 중복, 원문 글자 누락
    assert all(0 < len(r["text"]) <= SIZE for r in records)
    assert len({r["chunk_id"] for r in records}) == len(records)
    for (_, unit), _ in units:
        spans = fixed_spans(unit)
        assert spans[0][1] + "".join(t[OVERLAP:] for _, t in spans[1:]) == unit
    assert "".join("".join(u.split()) for (_, u), _ in units) == "".join(full.text.split())

    OUT_JSONL.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in records), encoding="utf-8")
    lengths = [len(r["text"]) for r in records]
    print(f"\nchunks.jsonl: 조 단위 {len(units)}개 -> 청크 {len(records)}개, 평균 {sum(lengths) / len(lengths):.0f}자")
    print("조항 비어 있음:", sum(not r["clause"] for r in records), "| 150자 미만:", sum(n < 150 for n in lengths))
    print("관별:", dict(Counter(r["section"] for r in records)))
    sparse = [r for r in records if info_ratio(r["text"]) < 0.5]
    print("공백·표 기호를 뺀 글자가 절반 미만인 청크:", len(sparse), [(r["chunk_id"], r["page"]) for r in sparse])
    if sparse:
        worst = min(sparse, key=lambda r: info_ratio(r["text"]))
        print("가장 심한 예:", worst["chunk_id"], f"{info_ratio(worst['text']):.2f}")
        print(worst["text"])
    print("\n조 단위 목록 (쪽, 길이, 조항):")
    for (start, unit), heading_at in units:
        print(" ", full.chunk(start, unit)["page"], len(unit), full.lookup(full.clauses, heading_at)[:50] or "(없음)")


if __name__ == "__main__":
    main()
