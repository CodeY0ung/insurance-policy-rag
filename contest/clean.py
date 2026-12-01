"""pymupdf4llm의 쪽별 출력에서 약관 글이 아닌 것을 뺀다. 약관 문장은 고치거나 요약하지 않는다.

1) 쪽 끝의 바닥글(상품명·특약 이름, 회사명, 쪽 번호)과 바코드 숫자 줄
2) 파서가 넣은 그림 글 표시 주석 (안의 글은 남긴다)
3) <br>은 공백으로, <u> <sup> <mark> 표시는 지우고 안의 글은 남긴다
4) 깨진 문자 U+FFFD는 공백으로 (194~196쪽은 원본 글자층의 공백 자리 제어 문자와 대응함)
5) 파서의 굵게 표시 ** 제거
표 기호 | 와 제목 기호 # 은 남긴다 (따로 실험).
"""
import re

BARCODE = re.compile(r"\d{12,}")
PICTURE = re.compile(r"<!--\s*(?:Start|End) of picture text\s*-->")
BREAK = re.compile(r"<br\s*/?>")
INLINE_TAG = re.compile(r"</?(?:u|sup|sub|mark)>")


def is_footer(line, page, removed_page_number):
    """쪽 끝에서부터 볼 때 바닥글인가. 제목 줄은 '이 쪽 번호로 끝나거나, 방금 지운 쪽 번호 바로 위'일 때만 지운다."""
    text = re.sub(r"^#{1,6}\s*", "", line.strip())
    if not text or BARCODE.fullmatch(text) or text == str(page):
        return True
    title = re.sub(rf"\s+{page}$", "", text)
    numbered = title != text
    looks_like_title = len(title) <= 60 and (
        title.startswith(("ThePride", "SHINHAN LIFE", "[별첨"))
        or re.search(r"(특약(A10|Ⅱ)?(\(무배당[^)]*\))?|\(무배당[^)]*\))$", title) is not None)
    return looks_like_title and (numbered or removed_page_number)


def strip_footer(text, page):
    """(본문, 지운 줄 목록)"""
    lines, removed, saw_number = text.split("\n"), [], False
    while lines and is_footer(lines[-1], page, saw_number):
        line = lines.pop()
        if line.strip():
            removed.append(line.strip())
            saw_number = saw_number or line.strip().endswith(str(page))
    return "\n".join(lines), removed


def clean_page(text, page):
    text, _ = strip_footer(text, page)
    text = "\n".join(l for l in text.split("\n") if not BARCODE.fullmatch(l.strip()))
    text = PICTURE.sub("", text)
    text = BREAK.sub(" ", text)
    text = INLINE_TAG.sub("", text)
    text = text.replace("�", " ").replace("**", "")
    return re.sub(r"[ \t]{2,}", " ", text)
