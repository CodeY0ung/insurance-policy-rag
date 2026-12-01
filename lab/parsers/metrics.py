"""파서 출력 판정. 정답은 PDF 자체의 공백 글자에서 만든다.

줄이 자동 줄바꿈된 곳에서
  - 앞줄이 공백 없이 끝나면: 단어 중간 → 이어 붙여야 정답 ("말합" + "니다")
  - 앞줄이 공백으로 끝나면: 단어 경계 → 띄어야 정답 ("손상된 " + "부위를")
"""
import html
import re

import pymupdf

QUOTES = str.maketrans({"“": '"', "”": '"', "‘": "'", "’": "'"})
NEW_ITEM = re.compile(r"^\s*([①-⑳]|제\s?\d+\s?[조관]|\d+[.)]\s|[가-하][.)]\s|[•※○●▶◆\-]|\(|<)")
HEADING = re.compile(r"^제\d+조(의\d+)?\s*[\(\[\"“【]")
FOOTER = re.compile(r"ThePride\s*신한우리아이치아보험")


def normalize(text):
    """판정과 무관한 표기 차이를 없앤다 (따옴표, HTML 문자, Markdown 기호)."""
    text = html.unescape(text or "").replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"<br\s*/?>", "\n", text).replace("**", "").translate(QUOTES)
    return re.sub(r"(?m)^[ \t]*(?:#{1,6}|[-*])[ \t]+", "", text)


def page_lines(page):
    flags = pymupdf.TEXTFLAGS_TEXT | pymupdf.TEXT_INHIBIT_SPACES  # 추출기가 만든 가짜 공백 끄기
    for block in page.get_text("dict", flags=flags)["blocks"]:
        for line in block.get("lines", []):
            yield "".join(s["text"] for s in line["spans"]), line["bbox"]


def paragraphs(page):
    """이 PDF는 줄마다 블록이 나뉘어 있어, 좌표(세로 간격·가로 겹침)로 문단을 다시 묶는다."""
    group = []
    for text, box in page_lines(page):
        if group:
            _, last = group[-1]
            height = last[3] - last[1]
            next_line = 0.6 * height <= box[1] - last[1] <= 2.0 * height
            overlaps = box[0] < last[2] and last[0] < box[2]
            if not (next_line and overlaps):
                yield group
                group = []
        group.append((text, box))
    if group:
        yield group


def gold_pairs(page):
    pairs = []
    page_chars = "".join("".join(t.split()) for t, _ in page_lines(page)).translate(QUOTES)
    for lines in paragraphs(page):
        right = max(box[2] for _, box in lines)
        for (a, box_a), (b, box_b) in zip(lines, lines[1:]):
            height = box_a[3] - box_a[1]
            wrapped = box_a[2] >= right - 1.5 * height and box_b[1] >= box_a[1] + 0.6 * height
            if not wrapped or not a.strip() or not b.strip():
                continue
            if a.rstrip().endswith((".", ":")) or HEADING.match(a) or NEW_ITEM.match(b):
                continue  # 문장·항목이 끝난 곳은 판정이 모호해 제외
            # 앞줄 끝 6글자와 뒷줄 첫 6글자(공백 제외)를 문맥으로 써서 출력에서 같은 위치를 찾는다
            tail = "".join(a.split()).translate(QUOTES)[-6:]
            head = "".join(b.split()).translate(QUOTES)[:6]
            if len(tail) + len(head) < 7 or not re.search("[가-힣]", tail + head):
                continue
            if page_chars.count(tail + head) != 1:
                continue  # 같은 문구가 또 나오면 다른 위치를 보고 판정할 수 있어 제외
            pairs.append({"tail": tail, "head": head, "mid_word": not a.endswith(" "),
                          "label": a.split()[-1] + ("+" if not a.endswith(" ") else " ␣ ") + b.split()[0]})
    return pairs


def loose(chars):
    """글자 사이의 공백 차이는 허용하는 정규식."""
    return r"\s*".join(map(re.escape, chars))


def pair_pattern(pair):
    return loose(pair["tail"]) + r"(\s*)" + loose(pair["head"])


def judge_pair(output, pair):
    match = re.search(pair_pattern(pair), output)
    if not match:
        return "missing", ""
    gap = match.group(1)
    snippet = match.group(0)
    if pair["mid_word"]:
        verdict = "joined" if not gap else "newline" if "\n" in gap else "space"
    else:
        verdict = "kept" if gap else "glued"
    return verdict, snippet


def squash(text):
    return re.sub(r"<[^>]+>|[\s|]", "", normalize(text))


def headings(page):
    """왼쪽 여백에서 시작하는 조 제목만 센다 (표 안의 조항 목록은 제외)."""
    return [text.strip() for text, box in page_lines(page) if box[0] < 60 and HEADING.match(text.strip())]


def heading_pairs(page):
    """조 제목 줄과 바로 다음 본문 줄. 출력에서 둘이 공백 없이 붙으면 구조가 깨진 것이다."""
    lines = list(page_lines(page))
    pairs = []
    for (a, box), (b, _) in zip(lines, lines[1:]):
        if box[0] < 60 and HEADING.match(a.strip()) and b.strip():
            pairs.append({"tail": "".join(a.split()).translate(QUOTES)[-6:],
                          "head": "".join(b.split()).translate(QUOTES)[:6]})
    return pairs


def heading_glued(output, pair):
    match = re.search(pair_pattern(pair), output)
    return bool(match) and not match.group(1)


def heading_found(output, heading):
    key = re.sub(r"\s", "", heading.translate(QUOTES))[:10]
    return any(re.sub(r"\s", "", line).startswith(key) for line in output.split("\n"))
