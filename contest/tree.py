"""PDF 줄 좌표에서 '계약 > 관 > 조 > 항·호, 표 > 행' 구조를 만든다 (Run 8).

줄(atom)      : 원문 한 줄. 표 안은 표를 행 순서, 칸 순서로 다시 읽은 줄이다.
블록(block)   : 같은 계약의 한 조(조가 없는 곳은 제목 줄부터 다음 제목 줄 앞까지). 제출 창은 블록을 넘지 않는다.
검색 단위(unit): 블록 안의 줄 범위. 항·호 묶음, 조 전체(또는 조 제목), 표 행.
제출 창(window): 검색 단위를 감싸는 연속한 줄 150~500자. 원문 글자만 쓰고 머리말은 넣지 않는다.

규칙은 약관의 서식(번호 모양, 왼쪽 위치)에 대한 일반 규칙이다. 특정 질문이나 쪽에 맞춘 규칙은 없다.
점검:  .venv\\Scripts\\python.exe -I -X utf8 contest\\tree.py
"""
import hashlib
import json
import os
import re
import sys
import unicodedata
from functools import lru_cache
from pathlib import Path

import pymupdf

CONTEST = Path(__file__).resolve().parent
CACHE = CONTEST / "cache"  # Git 제외. 지우면 다시 만든다.
sys.path.insert(0, str(CONTEST))
import baseline  # noqa: E402
import build_eval  # noqa: E402
import scorer  # noqa: E402

MAX_CHARS, MIN_CHARS = 500, 150
# Run 25 (실험): RAG_STRIP=1이면 제출 창을 공백·문장부호(유니코드 분류 P)를 뺀 글자로 500자까지 채운다. 기호(S)는 남긴다.
STRIP = os.environ.get("RAG_STRIP") == "1"
PACK, SPLIT_OVER = 300, 350      # 항이 SPLIT_OVER자를 넘으면 호·목에서 나눠 PACK자까지 묶는다
TINY = 60                        # 이보다 짧은 단위는 다음 단위에 붙인다
FOOTER_TOP = 795                 # 이 높이 아래의 줄은 바닥글 (쪽 높이 842)
HEADING_LEFT = 70                # 조 제목은 왼쪽 여백에서 시작한다

PART = re.compile(r"^제\s*\d+\s*관(?:\s|$)")
ARTICLE = re.compile(r"^(제\s*\d+\s*조(?:의\s*\d+)?)\s+(?!제\s*\d+\s*[항호조])(\S.*)$")
APPENDIX = re.compile(r"^(?:[\[【(<]\s*(?:부표|별표|별첨)|(?:부표|별표|별첨)\s*\d+\s*[｜|])")
SECTION = re.compile(r"^\d{1,2}\.\s")
CLAUSE = re.compile(r"^[①-⑳]")
ITEM = re.compile(r"^(\d{1,2}\.|[가-하]\.|\d{1,2}\))\s")


def tidy(text):
    return re.sub(r"[ \t]+", " ", re.sub(r"[\x00-\x1f ]", " ", text)).strip()


def page_lines(page):
    """바닥글을 뺀 [(bbox, 글자 크기, 글)] (PDF에 적힌 순서)."""
    result = []
    for block in page.get_text("dict", sort=False)["blocks"]:
        for line in block.get("lines", []):
            text = tidy("".join(s["text"] for s in line["spans"]))
            if not text or line["bbox"][1] >= FOOTER_TOP:
                continue
            if re.fullmatch(r"-\s*\d{1,3}\s*-|\d{12,}", text):
                continue
            result.append((line["bbox"], max(s["size"] for s in line["spans"]), text))
    return result


def usable_tables(page):
    """행과 열이 2개 이상인 바깥 표. 한 칸짜리 상자는 보통 줄로 읽는다."""
    tables = [t for t in page.find_tables().tables if t.row_count >= 2 and t.col_count >= 2]
    def inside(a, b):
        return a is not b and a.bbox[0] >= b.bbox[0] - 2 and a.bbox[1] >= b.bbox[1] - 2 \
            and a.bbox[2] <= b.bbox[2] + 2 and a.bbox[3] <= b.bbox[3] + 2
    return [t for t in tables if not any(inside(t, other) for other in tables)]


def table_rows(table):
    """[[줄, ...], ...] 표의 행마다의 줄. 칸의 줄 수가 모두 같으면(나란히 적은 목록) 줄끼리 짝짓는다."""
    rows = []
    for row in table.extract():
        cells = [[tidy(x) for x in c.split("\n") if tidy(x)] for c in row if c]
        cells = [c for c in cells if c]
        if not cells:
            continue
        if len(cells) > 1 and len(cells[0]) > 1 and len({len(c) for c in cells}) == 1:
            rows += [[" ".join(parts)] for parts in zip(*cells)]
        else:
            rows.append([line for cell in cells for line in cell])
    return rows


def page_atoms(number, page):
    """한 쪽의 줄 목록. 표 안의 줄은 표가 처음 나오는 자리에 행 순서로 끼워 넣는다."""
    tables = usable_tables(page)
    done, atoms = set(), []
    for bbox, size, text in page_lines(page):
        x, y = (bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2
        hit = next((n for n, t in enumerate(tables)
                    if t.bbox[0] <= x <= t.bbox[2] and t.bbox[1] <= y <= t.bbox[3]), None)
        if hit is None:
            atoms.append({"page": number, "x": bbox[0], "size": size, "text": text, "table": None})
        elif hit not in done:
            done.add(hit)
            rows = table_rows(tables[hit])
            header = " | ".join(rows[0]) if rows else ""
            for r, lines in enumerate(rows):
                atoms += [{"page": number, "x": bbox[0], "size": size, "text": line,
                           "table": (number, hit, r), "header": header} for line in lines]
    return atoms


def is_contents(atoms):
    """첫머리에 '목차'가 있거나, 줄의 70% 이상이 관·조·부표 제목 모양인 쪽 (목차의 이어지는 쪽)."""
    if any("목차" in scorer.normalize(a["text"]) for a in atoms[:3]):
        return True
    headings = sum(bool(ARTICLE.match(a["text"]) or PART.match(a["text"]) or APPENDIX.match(a["text"])) for a in atoms)
    return headings >= 5 and headings >= 0.7 * len(atoms)


def cache_path():
    """파싱 결과 저장 위치. 약관 PDF, 이 파일, 계약 이름 규칙(build_eval.py)의 내용, PyMuPDF 판이 바뀌면 이름이 바뀐다."""
    digest = hashlib.sha1()
    for part in (Path(baseline.PDF).read_bytes(), Path(__file__).read_bytes(),
                 Path(build_eval.__file__).read_bytes(), pymupdf.VersionBind.encode()):
        digest.update(hashlib.sha1(part).digest())
    return CACHE / f"tree_blocks_{digest.hexdigest()[:16]}.json"


def restore(saved):
    """JSON은 튜플을 리스트로 바꾸므로 표 자리 (쪽, 표, 행)를 튜플로 되돌린다."""
    for block in saved:
        for atom in block["atoms"]:
            if atom["table"] is not None:
                atom["table"] = tuple(atom["table"])
    return saved


@lru_cache(maxsize=1)
def blocks():
    """[{rider, part, article, title, atoms}] 문서 순서. 저장한 파싱 결과가 있으면 읽는다 (Run 13)."""
    path = cache_path()
    if path.exists():
        return restore(json.loads(path.read_text(encoding="utf-8")))
    result = parse_blocks()
    CACHE.mkdir(exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    temp.replace(path)
    return result


def parse_blocks():
    """PDF를 읽어 블록을 만든다 (1~2분)."""
    with pymupdf.open(baseline.PDF) as doc:
        starts = [(page, title) for level, title, page in doc.get_toc() if level == 2]
        result, current, part, previous_rider = [], None, "", None
        for number, page in enumerate(doc, 1):
            rider = build_eval.rider_of(number, starts)
            atoms = page_atoms(number, page)
            contents = is_contents(atoms)  # 목차 쪽은 조로 나누지 않는다
            if rider != previous_rider:
                current, part, previous_rider = None, "", rider
            for atom in atoms:
                text, new = atom["text"], None
                if atom["table"] is None and not contents:
                    article = ARTICLE.match(text) if atom["x"] < HEADING_LEFT else None
                    if PART.match(text) and (atom["size"] >= 14.4 or atom["x"] < HEADING_LEFT):
                        part = text
                        new = ("", "")
                    elif article:
                        new = (article.group(1).replace(" ", ""), article.group(2))
                    elif APPENDIX.match(text) and atom["x"] < HEADING_LEFT:
                        part = text[:40]
                        new = ("", "")
                    elif number >= 78 and rider in ("주계약", "별첨") and atom["x"] < 50 \
                            and atom["size"] >= 12.4 and SECTION.match(text):
                        new = ("", text[:40])  # 부표 안의 번호 제목
                if current is None or new is not None:
                    # 관 제목만 있는 블록은 다음 조에 합친다
                    heading_only = current is not None and len(current["atoms"]) == 1 \
                        and PART.match(current["atoms"][0]["text"])
                    if heading_only:
                        current.update(article=new[0], title=new[1], part=part)
                    else:
                        current = {"rider": rider, "part": part, "article": new[0] if new else "",
                                   "title": new[1] if new else "", "atoms": []}
                        result.append(current)
                current["atoms"].append(atom)
    return [b for b in result if b["atoms"]]


def squeeze(text):
    """공백(줄바꿈 포함)과 문장부호(분류 P)를 뺀 글자. 채점의 정규화에서 어차피 지워지는 문자다 (NFKC는 하지 않는다)."""
    return "".join(c for c in text if not c.isspace() and not unicodedata.category(c).startswith("P"))


def wlen(block, i, j):
    """제출 창의 길이 기준. 기본은 원문 글자 수, STRIP이면 공백·문장부호를 뺀 글자 수."""
    if STRIP:
        return sum(len(squeeze(a["text"])) for a in block["atoms"][i:j])
    return length(block, i, j)


def length(block, i, j):
    """블록의 i번째 줄부터 j번째 줄 앞까지를 줄바꿈으로 이은 길이."""
    return sum(len(a["text"]) for a in block["atoms"][i:j]) + max(0, j - i - 1)


def segments(block, i, j, starts_here):
    """[i, j)를 starts_here(줄)가 참인 줄 앞에서 나눈다."""
    cuts = [i] + [n for n in range(i + 1, j) if starts_here(block["atoms"][n])] + [j]
    return list(zip(cuts, cuts[1:]))


def pack(block, spans, limit):
    """이웃한 범위를 합친 길이가 limit 이하인 동안 묶는다."""
    result = []
    for i, j in spans:
        if result and length(block, result[-1][0], j) <= limit:
            result[-1] = (result[-1][0], j)
        else:
            result.append((i, j))
    return result


def clause_units(block):
    """항·호 단위 [(i, j)]."""
    spans = []
    for i, j in segments(block, 0, len(block["atoms"]), lambda a: bool(CLAUSE.match(a["text"]))):
        if length(block, i, j) <= SPLIT_OVER:
            spans.append((i, j))
            continue
        pieces = pack(block, segments(block, i, j, lambda a: bool(ITEM.match(a["text"]))), PACK)
        for a, b in pieces:
            if length(block, a, b) <= MAX_CHARS - 50:
                spans.append((a, b))
            else:  # 번호가 없는 긴 글은 줄 단위로 묶는다
                spans += pack(block, [(n, n + 1) for n in range(a, b)], PACK)
    merged = []
    for i, j in spans:
        if merged and length(block, *merged[-1]) < TINY and length(block, merged[-1][0], j) <= MAX_CHARS:
            merged[-1] = (merged[-1][0], j)
        else:
            merged.append((i, j))
    return merged


def grow(block, i, j, order):
    """[i, j)에서 시작해 MAX_CHARS를 넘지 않는 동안 줄을 붙인다. order는 먼저 늘릴 방향."""
    n = len(block["atoms"])
    while j - i > 1 and wlen(block, i, j) > MAX_CHARS:
        j -= 1
    if order == "center":
        turn, stuck = 1, 0
        while stuck < 2:
            a, b = (i, j + 1) if turn > 0 else (i - 1, j)
            if 0 <= a and b <= n and wlen(block, a, b) <= MAX_CHARS:
                i, j, stuck = a, b, 0
            else:
                stuck += 1
            turn = -turn
        return i, j
    for direction in (("right", "left") if order == "forward" else ("left", "right")):
        while True:
            a, b = (i, j + 1) if direction == "right" else (i - 1, j)
            if not (0 <= a and b <= n and wlen(block, a, b) <= MAX_CHARS):
                break
            i, j = a, b
    return i, j


def path(block, line):
    """색인에만 붙이는 경로: 계약 > 관 > 조(제목) > 항."""
    parts = [build_eval.short_name(block["rider"])]
    if block["part"]:
        parts.append(block["part"][:30])
    if block["article"]:
        parts.append(f"{block['article']}({block['title'][:30]})")
    elif block["title"]:
        parts.append(block["title"][:30])
    clause = next((a["text"][0] for a in reversed(block["atoms"][:line + 1]) if CLAUSE.match(a["text"])), "")
    if clause:
        parts.append(f"{ord(clause) - ord('①') + 1}항")
    return " > ".join(parts)


def window(blocks_, b, i, j):
    block = blocks_[b]
    atoms = block["atoms"][i:j]
    texts = [a["text"] for a in atoms]
    size = (lambda t: len(squeeze(t))) if STRIP else len
    joined = (lambda ts: "".join(squeeze(t) for t in ts)) if STRIP else (lambda ts: "\n".join(ts))
    if size(joined(texts)) < MIN_CHARS and b + 1 < len(blocks_) and blocks_[b + 1]["rider"] == block["rider"]:
        # 블록 전체가 150자보다 짧으면 다음 블록의 앞부분을 이어 붙인다 (원문에서 연속한 줄)
        for atom in blocks_[b + 1]["atoms"]:
            if size(joined(texts + [atom["text"]])) > MAX_CHARS:
                break
            texts.append(atom["text"])
    text = joined(texts)
    result = {"source": b, "start": i, "end": j, "rider": block["rider"], "page": atoms[0]["page"],
              "text": text[:MAX_CHARS], "path": path(block, i)}
    if STRIP:
        result["shown"] = "\n".join(texts)  # 순위 모델·LLM에게 보여 주는 읽을 수 있는 원문
    return result


def windows_for(blocks_, b, i, j):
    block = blocks_[b]
    seen, result = set(), []
    for order in ("forward", "center", "backward"):
        span = grow(block, i, j, order)
        if span not in seen:
            seen.add(span)
            result.append(window(blocks_, b, *span))
    return result


def table_row_units(block):
    """[(i, j, 표 머리 행)] 머리 행 자체는 뺀다."""
    result, n = [], 0
    atoms = block["atoms"]
    while n < len(atoms):
        key = atoms[n]["table"]
        end = n + 1
        if key is not None:
            while end < len(atoms) and atoms[end]["table"] == key:
                end += 1
            if key[2] > 0:
                result.append((n, end, atoms[n]["header"]))
        n = end
    return result


def units(table_units=False):
    """[{kind, rider, page, body, path, windows}] body는 색인할 원문 부분."""
    all_blocks = blocks()
    result, seen = [], set()

    def add(kind, b, i, j, body=None, windows=None):
        if (b, i, j, kind == "row") in seen:
            return
        seen.add((b, i, j, kind == "row"))
        block = all_blocks[b]
        text = body or "\n".join(a["text"] for a in block["atoms"][i:j])[:MAX_CHARS]
        result.append({"kind": kind, "rider": block["rider"], "page": block["atoms"][i]["page"],
                       "body": text, "path": path(block, i),
                       "windows": windows or windows_for(all_blocks, b, i, j)})

    for b, block in enumerate(all_blocks):
        for i, j in clause_units(block):
            add("clause", b, i, j)
        n = len(block["atoms"])
        if length(block, 0, n) <= MAX_CHARS:
            add("article", b, 0, n)
        elif block["article"]:  # 긴 조는 제목만 색인하고 조 앞부분을 제출한다
            add("title", b, 0, 1, windows=[window(all_blocks, b, *grow(block, 0, 1, "forward"))])
        if table_units:
            for i, j, header in table_row_units(block):
                body = (header[:150] + "\n" + "\n".join(a["text"] for a in block["atoms"][i:j]))[:MAX_CHARS]
                add("row", b, i, j, body=body)
    return result


def check():
    """누락 검사: 쪽마다 원문(바닥글 제외) 2-gram이 트리의 줄에 남아 있는 비율."""
    all_blocks = blocks()
    kept = {}
    for block in all_blocks:
        for atom in block["atoms"]:
            kept.setdefault(atom["page"], []).append(atom["text"])
    low = []
    with pymupdf.open(baseline.PDF) as doc:
        for number, page in enumerate(doc, 1):
            source = "".join(t for _, _, t in page_lines(page))
            if len(scorer.normalize(source)) < 20:
                continue
            ratio = scorer.coverage(source, "".join(kept.get(number, [])))
            if ratio < 0.97:
                low.append((number, round(ratio, 3)))
    sizes = sorted(len(w["text"]) for u in units(True) for w in u["windows"])
    kinds = {}
    for unit in units(True):
        kinds[unit["kind"]] = kinds.get(unit["kind"], 0) + 1
    print(f"블록 {len(all_blocks)}개 (조 {sum(bool(b['article']) for b in all_blocks)}개), 검색 단위 {kinds}")
    print(f"제출 창 {len(sizes)}개: 글자 수 중앙값 {sizes[len(sizes) // 2]}, 최대 {sizes[-1]}, "
          f"150자 미만 {sum(s < MIN_CHARS for s in sizes)}개")
    print(f"원문 2-gram 보존이 97% 미만인 쪽 {len(low)}개: {sorted(low, key=lambda x: x[1])[:15]}")


if __name__ == "__main__":
    check()
