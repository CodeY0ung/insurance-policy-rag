"""평가셋 v3 (쪽 그림 기반): 정답 근거를 파서 글이 아니라 PDF 쪽 그림에서 적는다.

LLM 작업은 Claude Code 워크플로(Sonnet 생성·검수, Opus 총괄)가 하고, 이 스크립트는 그림·작업 파일·코드 검사만 한다.
  .venv\\Scripts\\python.exe -I -X utf8 eval\\build_v3.py <단계> <작업 폴더> [워크플로 결과 파일]
    prepare             쪽 그림과 생성 묶음 목록(gen_batches.json)
    check   <결과>      생성 결과를 코드 검사하고 검수 입력(ver_NN.json)을 만든다
    finalize <결과>     검수·감사 결과를 반영해 eval/v3/image_tune.json, image_confirm.json 저장
대회 질문 파일은 읽지 않는다.
"""
import json
import random
import re
import sys
from collections import Counter
from pathlib import Path

import pymupdf

EVAL = Path(__file__).resolve().parent
sys.path.insert(0, str(EVAL))
sys.path.insert(0, str(EVAL.parent / "contest"))
import build_eval as B  # noqa: E402
import scorer  # noqa: E402
import tree  # noqa: E402  (표가 있는 쪽을 표본 후보로 고를 때만 쓴다)

SEED = 20261203
OUT = EVAL / "v3"
DPI = 110
GENERATORS, VERIFIERS = 5, 3
CONFIRM_SHARE = 1 / 3
BAG_FLOOR = 0.8  # 근거 글자가 그 쪽(두 추출기)에 이만큼도 없으면 옮겨 적기 오류로 본다
BANNED = re.compile(r"((?<![가-힣])위의\s|(?<![가-힣])위 표|이 조항|해당 표|해당 조|다음 중|아래 표|그림|이 쪽|페이지|제\s*\d+\s*조)")


def section(page):
    if page < 32:
        return "guide"
    if page < 78:
        return "main"
    if page < 83:
        return "main_table"
    return "rider" if page < 231 else "attachment"


def sample_pages(doc, rng):
    """표 쪽 30, 본문(주계약·특약) 쪽 42, 별첨 10, 안내자료 8. 쪽당 자리 2개."""
    usable = [n for n in range(1, len(doc) + 1) if len(scorer.normalize(doc[n - 1].get_text())) >= 250
              and not tree.is_contents(tree.page_atoms(n, doc[n - 1]))]
    with_table = [n for n in usable if tree.usable_tables(doc[n - 1])]
    chosen = {"table": rng.sample(with_table, min(30, len(with_table)))}
    for name, keep, count in (("text", lambda n: section(n) in ("main", "rider"), 42),
                              ("attachment", lambda n: section(n) == "attachment", 10),
                              ("guide", lambda n: section(n) == "guide", 8)):
        pool = [n for n in usable if keep(n) and n not in chosen["table"]]
        chosen[name] = rng.sample(pool, min(count, len(pool)))
    return chosen


def prepare(work):
    rng = random.Random(SEED)
    doc = pymupdf.open(B.PDF)
    starts = [(page, title) for level, title, page in doc.get_toc() if level == 2]
    chosen = sample_pages(doc, rng)
    (work / "pages").mkdir(parents=True, exist_ok=True)
    slots = []
    for source, pages in chosen.items():
        for page in sorted(pages):
            image = work / "pages" / f"p{page:03d}.png"
            doc[page - 1].get_pixmap(dpi=DPI).save(image)
            for part in (1, 2):
                rider = B.rider_of(page, starts)
                slots.append({"page": page, "part": part, "source": source, "stratum": section(page),
                              "rider": rider, "layer": "table" if source == "table" else "text",
                              "image": str(image).replace("\\", "/")})
    for layer in ("table", "text"):  # 층마다 말투를 반씩
        group = [s for s in slots if s["layer"] == layer]
        styles = (["colloquial", "formal"] * len(group))[:len(group)]
        rng.shuffle(styles)
        for slot, style in zip(group, styles):
            slot["style"] = style
    for number, slot in enumerate(sorted(slots, key=lambda s: (s["page"], s["part"])), 1):
        slot.update(slot=f"i{number:03d}", two_part=rng.random() < 0.18,
                    rider_specified=slot["stratum"] == "rider" and rng.random() < 0.45)
        slot["rider_name"] = B.short_name(slot["rider"]) if slot["rider_specified"] else ""
    slots.sort(key=lambda s: s["slot"])
    pages = sorted({s["page"] for s in slots})
    rng.shuffle(pages)
    batches = [[s for s in slots if s["page"] in set(pages[n::GENERATORS])] for n in range(GENERATORS)]
    (work / "slots.json").write_text(json.dumps(slots, ensure_ascii=False), encoding="utf-8")
    (work / "gen_batches.json").write_text(json.dumps(batches, ensure_ascii=False), encoding="utf-8")
    print(f"쪽 {len(pages)}개, 자리 {len(slots)}개, 묶음 {[len(b) for b in batches]}")
    print({k: len(v) for k, v in chosen.items()}, "| 말투", dict(Counter(s["style"] for s in slots)),
          "| 두 가지", sum(s["two_part"] for s in slots), "| 특약 이름", sum(s["rider_specified"] for s in slots))


def result_of(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return data.get("result", data)


def check(work, result_path):
    slots = {s["slot"]: s for s in json.loads((work / "slots.json").read_text(encoding="utf-8"))}
    generated = {row["slot"]: row for row in result_of(result_path)["items"]}
    pages = {i + 1: p.get_text() for i, p in enumerate(pymupdf.open(B.PDF))}
    import pypdfium2
    other = pypdfium2.PdfDocument(B.PDF)
    second = {i + 1: other[i].get_textpage().get_text_range() for i in range(len(other))}
    candidates, dropped = [], []
    for key, slot in slots.items():
        row = generated.get(key)
        if row is None or row.get("skip"):
            dropped.append({"slot": key, "why": "응답 없음" if row is None else "생성자 건너뜀",
                            "detail": (row or {}).get("skip_reason", "")})
            continue
        question, evidence = row["question"].strip(), row["evidence"].strip()
        size = len(scorer.normalize(evidence))
        # 옮겨 적기 검사: 글 순서와 무관하게 그 쪽(다음 쪽 첫 부분 포함)에 있는 글자 조각인지만 본다
        bag = max(scorer.coverage(evidence, text.get(slot["page"], "") + text.get(slot["page"] + 1, "")[:600])
                  for text in (pages, second))
        why = None
        if not 15 <= size <= 330:
            why = "근거 길이"
        elif bag < BAG_FLOOR:
            why = "근거 글자가 쪽에 없음"
        elif not 10 <= len(question) <= 140 or BANNED.search(question):
            why = "질문 표현"
        elif slot["rider_specified"] and slot["rider_name"] not in question:
            why = "특약 이름 누락"
        elif not slot["rider_specified"] and "특약" in question and slot["stratum"] == "rider" \
                and any(B.short_name(t) in question for t in {s["rider"] for s in slots.values()
                                                              if s["stratum"] == "rider"}):
            why = "지정하지 않은 특약 이름"
        elif any(c["page"] == slot["page"] and scorer.coverage(evidence, c["evidence"]) >= 0.75 for c in candidates):
            why = "근거 중복"
        if why:
            dropped.append({"slot": key, "why": why, "page": slot["page"], "question": question,
                            "evidence": evidence, "bag": round(bag, 3)})
            continue
        wanted = scorer.bigrams(question)
        overlap = sum((wanted & scorer.bigrams(evidence)).values()) / max(1, sum(wanted.values()))
        candidates.append({**slot, "question": question, "evidence": evidence, "answer": row.get("answer", ""),
                           "lexical_overlap": round(overlap, 2), "bag": round(bag, 3)})
    for n in range(VERIFIERS):
        batch = [{k: c[k] for k in ("slot", "page", "image", "layer", "style", "two_part", "rider_specified",
                                    "rider_name", "stratum", "question", "evidence")}
                 for c in candidates[n::VERIFIERS]]
        (work / f"ver_{n + 1:02d}.json").write_text(json.dumps(batch, ensure_ascii=False, indent=1), encoding="utf-8")
    (work / "candidates.json").write_text(json.dumps({"candidates": candidates, "dropped": dropped},
                                                     ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"코드 검사 통과 {len(candidates)}, 탈락 {len(dropped)}: {dict(Counter(d['why'] for d in dropped))}")


def finalize(work, result_path):
    data = json.loads((work / "candidates.json").read_text(encoding="utf-8"))
    result = result_of(result_path)
    verdicts = {v["slot"]: v for v in result["verdicts"]}
    audits = {a["slot"]: a for a in result["audit"]["decisions"]}
    flags = ("transcribed", "answerable", "standalone", "unambiguous", "natural", "layer_ok")
    items, rejected = [], Counter()
    for c in data["candidates"]:
        verdict, audit = verdicts.get(c["slot"]), audits.get(c["slot"])
        if not verdict or not all(verdict.get(f) is True for f in flags):
            rejected["검수 탈락"] += 1
            continue
        if not audit or audit.get("decision") != "keep":
            rejected["총괄 탈락"] += 1
            continue
        keys = ("slot", "page", "stratum", "layer", "style", "two_part", "rider", "rider_specified", "question",
                "evidence", "answer", "lexical_overlap")
        items.append({"id": c["slot"], **{k: c[k] for k in keys}, "type": c["layer"],
                      "evidences": [{"page": c["page"], "rider": c["rider"], "text": c["evidence"]}],
                      "human_review": None})
    # 같은 쪽의 문항은 같은 쪽 모음에 두고, 층별로 약 1/3을 확인용으로 남긴다
    pages = sorted({i["page"] for i in items})
    random.Random(SEED).shuffle(pages)
    want = {k: v * CONFIRM_SHARE for k, v in Counter(i["layer"] for i in items).items()}
    have, confirm_pages = Counter(), set()
    for page in pages:
        counts = Counter(i["layer"] for i in items if i["page"] == page)
        if all(have[k] + v <= want[k] + 1 for k, v in counts.items()):
            have.update(counts)
            confirm_pages.add(page)
    OUT.mkdir(exist_ok=True)
    for name, group in (("image_tune", [i for i in items if i["page"] not in confirm_pages]),
                        ("image_confirm", [i for i in items if i["page"] in confirm_pages])):
        (OUT / f"{name}.json").write_text(json.dumps(group, ensure_ascii=False, indent=1), encoding="utf-8")
        print(name, len(group), "| 층", dict(Counter(i["layer"] for i in group)), "| 말투",
              dict(Counter(i["style"] for i in group)), "| 두 가지", sum(i["two_part"] for i in group),
              "| 특약 지정", sum(i["rider_specified"] for i in group))
    (OUT / "build_log.json").write_text(json.dumps(
        {**data, "verdicts": list(verdicts.values()), "audit": result["audit"]}, ensure_ascii=False), encoding="utf-8")
    print("제외", dict(rejected))


if __name__ == "__main__":
    step, work = sys.argv[1], Path(sys.argv[2])
    if step == "prepare":
        prepare(work)
    else:
        {"check": check, "finalize": finalize}[step](work, sys.argv[3])
