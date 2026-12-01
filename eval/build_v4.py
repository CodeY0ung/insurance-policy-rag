"""평가셋 v4: 말투·길이·주제 비율을 대회 질문의 전체 통계에 맞추고, 정답은 쪽 그림에서 적는다.

  .venv\\Scripts\\python.exe -I -X utf8 eval\\build_v4.py <단계> <작업 폴더> [워크플로 결과 파일]
    prepare              문항 자리, 쪽 그림, 생성 묶음(gen_N.json)
    check    <생성 결과> 코드 검사, 다른 정답 후보 구간, 검수 묶음(ver_N.json)
    finalize <검수 결과> 통과 문항에서 주제 비율에 맞춰 100개를 무작위로 뽑아 eval/v4/set.json 저장
대회 질문은 이 스크립트에서 읽지 않는다. 아래 SHARES는 따로 한 번 집계한 비율(%)만 옮긴 것이다 (run_log Run 11).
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
import build_v2  # noqa: E402
import build_v3  # noqa: E402
import scorer  # noqa: E402
import tree  # noqa: E402  (조 제목으로 표본을 뽑을 때만 쓴다. 정답 글에는 쓰지 않는다)
from build_v4_topics import topic_of  # noqa: E402

SEED = 20261204
OUT = EVAL / "v4"
SLOTS, TARGET = 140, 100
GENERATORS, VERIFIERS = 4, 3
SHARES = {"보장 내용": 20.4, "분류 안 됨": 18.4, "보험료 납입·부활": 14.8, "장해·재해·질병 분류": 13.6,
          "청구·지급 절차": 11.6, "계약 성립·변경·갱신": 11.6, "해지·환급·철회·대출": 8.4,
          "분쟁·개인정보·기타": 0.8, "알릴 의무": 0.4}
LENGTHS = [36, 40, 44, 48, 52, 52, 56, 60, 66, 73]
RIDER_SHARE, TWO_PART_SHARE, SITUATION_SHARE = 0.22, 0.11, 0.10


def quotas(total):
    """SHARES에 비례한 정수 몫 (합 = total, 나머지는 소수 부분이 큰 순)."""
    raw = {k: v * total / sum(SHARES.values()) for k, v in SHARES.items()}
    result = {k: int(v) for k, v in raw.items()}
    for key in sorted(raw, key=lambda k: -(raw[k] - result[k]))[:total - sum(result.values())]:
        result[key] += 1
    return result


def pools(doc, starts):
    """주제 -> [(계약, 조 이름, 쪽 목록)]"""
    result = {name: [] for name in SHARES}
    for block in tree.blocks():
        if not block["article"]:
            continue
        topic = topic_of(block["title"])
        pages = sorted({a["page"] for a in block["atoms"]})[:3]
        if topic in result and topic not in ("분류 안 됨", "장해·재해·질병 분류"):
            result[topic].append((block["rider"], f"{block['article']} {block['title']}", pages))
    usable = [n for n in range(1, len(doc) + 1) if len(scorer.normalize(doc[n - 1].get_text())) >= 250
              and not tree.is_contents(tree.page_atoms(n, doc[n - 1]))]
    classification = [n for n in usable if n == 82 or n >= 263 or 205 <= n <= 220]
    result["장해·재해·질병 분류"] = [(B.rider_of(n, starts), "", [n]) for n in classification]
    result["분류 안 됨"] = [(B.rider_of(n, starts), "", [n]) for n in usable if n < 231]
    return result


def pick(rng, pool, count):
    """같은 조 이름(여러 계약의 같은 조항)은 한 번씩 먼저 뽑고, 모자라면 다시 돈다."""
    items = pool[:]
    rng.shuffle(items)
    rounds, seen = [], Counter()
    for item in items:
        key = item[1] or tuple(item[2])
        rounds.append((seen[key], len(rounds), item))
        seen[key] += 1
    ordered = [item for _, _, item in sorted(rounds, key=lambda r: r[:2])]
    return [ordered[n % len(ordered)] for n in range(count)]


def prepare(work):
    rng = random.Random(SEED)
    doc = pymupdf.open(B.PDF)
    starts = [(page, title) for level, title, page in doc.get_toc() if level == 2]
    pool = pools(doc, starts)
    slots = []
    for topic, count in quotas(SLOTS).items():
        for rider, article, pages in pick(rng, pool[topic], count) if count else []:
            slots.append({"topic": topic, "rider": rider, "article": article, "pages": pages})
    rng.shuffle(slots)
    riders = [s for s in slots if 83 <= s["pages"][0] < 231]
    specified = {id(s) for s in rng.sample(riders, min(len(riders), round(RIDER_SHARE * len(slots))))}
    two = set(rng.sample(range(len(slots)), round(TWO_PART_SHARE * len(slots))))
    situation = set(rng.sample(range(len(slots)), round(SITUATION_SHARE * len(slots))))
    (work / "pages").mkdir(parents=True, exist_ok=True)
    for n, slot in enumerate(slots):
        images = []
        for page in slot["pages"]:
            path = work / "pages" / f"p{page:03d}.png"
            if not path.exists():
                doc[page - 1].get_pixmap(dpi=build_v3.DPI).save(path)
            images.append(str(path).replace("\\", "/"))
        slot.update(slot=f"w{n + 1:03d}", images=images, rider_specified=id(slot) in specified,
                    rider_name=B.short_name(slot["rider"]) if id(slot) in specified else "",
                    ending="해요체" if n % 2 else "반말", length=LENGTHS[n % len(LENGTHS)],
                    two_part=n in two, situation=n in situation)
    (work / "slots.json").write_text(json.dumps(slots, ensure_ascii=False), encoding="utf-8")
    keys = ("slot", "images", "pages", "article", "topic", "rider_specified", "rider_name", "ending", "length",
            "two_part", "situation")
    for n in range(GENERATORS):
        batch = sorted(slots, key=lambda s: s["pages"])[n::GENERATORS]
        (work / f"gen_{n + 1}.json").write_text(json.dumps([{k: s[k] for k in keys} for s in batch],
                                                           ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"자리 {len(slots)} | 주제 {dict(Counter(s['topic'] for s in slots).most_common())}")
    print(f"특약 이름 {len(specified)} | 두 가지 {len(two)} | 상황 {len(situation)} | 그림 "
          f"{len(list((work / 'pages').glob('*.png')))}장")


def supplement(work, result_path, count=45):
    """근거가 겹쳐 빠진 만큼, 아직 쓰지 않은 조 이름·쪽에서 자리를 더 만든다 (gen_5.json, gen_6.json)."""
    count = int(count)
    rng = random.Random(SEED + 1)
    slots = json.loads((work / "slots.json").read_text(encoding="utf-8"))
    generated = {r["slot"]: r for r in build_v3.result_of(result_path)["items"] if not r.get("skip")}
    doc = pymupdf.open(B.PDF)
    starts = [(page, title) for level, title, page in doc.get_toc() if level == 2]
    used_titles = {s["article"].split(" ", 1)[-1] for s in slots if s["article"]}
    used_pages = {r["page"] for r in generated.values()}
    pool = pools(doc, starts)
    fresh = {}
    for topic, items in pool.items():
        rest = [i for i in items if (i[1] and i[1].split(" ", 1)[-1] not in used_titles) or
                (not i[1] and not set(i[2]) & used_pages)]
        rng.shuffle(rest)
        fresh[topic] = list({(i[1].split(" ", 1)[-1] or str(i[2])): i for i in rest}.values())
    weights = {k: SHARES[k] for k in fresh if fresh[k]}
    added = []
    while len(added) < count and any(fresh[k] for k in weights):
        # 지금까지 뽑은 수가 비율에 비해 가장 적은 주제부터 하나씩
        key = min((k for k in weights if fresh[k]),
                  key=lambda k: (sum(a["topic"] == k for a in added) + 1) / weights[k])
        rider, article, pages = fresh[key].pop()
        added.append({"topic": key, "rider": rider, "article": article, "pages": pages})
    riders = [s for s in added if 83 <= s["pages"][0] < 231]
    specified = {id(s) for s in rng.sample(riders, min(len(riders), round(RIDER_SHARE * len(added))))}
    first = len(slots) + 1
    two = set(rng.sample(range(len(added)), round(TWO_PART_SHARE * len(added))))
    situation = set(rng.sample(range(len(added)), round(SITUATION_SHARE * len(added))))
    for n, slot in enumerate(added):
        images = []
        for page in slot["pages"]:
            path = work / "pages" / f"p{page:03d}.png"
            if not path.exists():
                doc[page - 1].get_pixmap(dpi=build_v3.DPI).save(path)
            images.append(str(path).replace("\\", "/"))
        slot.update(slot=f"w{first + n:03d}", images=images, rider_specified=id(slot) in specified,
                    rider_name=B.short_name(slot["rider"]) if id(slot) in specified else "",
                    ending="해요체" if n % 2 else "반말", length=LENGTHS[n % len(LENGTHS)],
                    two_part=n in two, situation=n in situation)
    (work / "slots.json").write_text(json.dumps(slots + added, ensure_ascii=False), encoding="utf-8")
    keys = ("slot", "images", "pages", "article", "topic", "rider_specified", "rider_name", "ending", "length",
            "two_part", "situation")
    taken = [r["evidence"][:60] for r in generated.values()]
    for n in range(2):
        batch = sorted(added, key=lambda s: s["pages"])[n::2]
        (work / f"gen_{n + 5}.json").write_text(json.dumps(
            {"already_used_evidence_starts": taken, "slots": [{k: s[k] for k in keys} for s in batch]},
            ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"보충 자리 {len(added)} | 주제 {dict(Counter(s['topic'] for s in added).most_common())} | 특약 이름 {len(specified)}")


def check(work, result_path):
    slots = {s["slot"]: s for s in json.loads((work / "slots.json").read_text(encoding="utf-8"))}
    generated = {row["slot"]: row for row in build_v3.result_of(result_path)["items"]}
    _, pages, second, starts = B.load_pages()
    raw = {i + 1: p.get_text() for i, p in enumerate(pymupdf.open(B.PDF))}
    candidates, dropped = [], []
    for key, slot in slots.items():
        row = generated.get(key)
        if row is None or row.get("skip"):
            dropped.append({"slot": key, "why": "응답 없음" if row is None else "생성자 건너뜀",
                            "detail": (row or {}).get("skip_reason", "")})
            continue
        question, evidence, page = row["question"].strip(), row["evidence"].strip(), row.get("page")
        why = None
        if page not in slot["pages"]:
            why = "지정하지 않은 쪽"
        else:
            bag = max(scorer.coverage(evidence, t.get(page, "") + t.get(page + 1, "")[:600]) for t in (raw, second))
            if not 15 <= len(scorer.normalize(evidence)) <= 330:
                why = "근거 길이"
            elif bag < build_v3.BAG_FLOOR:
                why = "근거 글자가 쪽에 없음"
            elif not 10 <= len(question) <= 120 or build_v3.BANNED.search(question):
                why = "질문 표현"
            elif re.search(r"(니까|시오)[\?\.\s]*$", question):
                why = "격식체"
            elif slot["rider_specified"] and slot["rider_name"] not in question:
                why = "특약 이름 누락"
            elif any(scorer.coverage(evidence, c["evidence"]) >= 0.75 and
                     (not slot["rider_specified"] or c["rider"] == B.rider_of(page, starts)) for c in candidates):
                why = "근거 중복"
        if why:
            dropped.append({"slot": key, "why": why, "page": page, "question": question, "evidence": evidence})
            continue
        rider = B.rider_of(page, starts)
        candidate = {**slot, "page": page, "rider": rider, "question": question, "evidence": evidence,
                     "answer": row.get("answer", ""), "evidences": [{"page": page, "rider": rider, "text": evidence}]}
        candidates.append(candidate)
    grams = {p: scorer.bigrams(B.with_next(pages, p)) for p in pages}
    for c in candidates:  # 특약을 지정하지 않은 문항만 다른 위치를 찾는다
        c["alternates"] = [] if c["rider_specified"] else build_v2.alternates(c, pages, grams, starts, limit=4)
    for n in range(VERIFIERS):
        batch = [{**{k: c[k] for k in ("slot", "page", "images", "rider_specified", "rider_name", "two_part",
                                       "question", "evidence")},
                  "alternates": [{"alt": f"A{m}", "where": f"{a['rider']} {a['page']}쪽", "text": a["text"],
                                  "context": " ".join(a["context"].split())}
                                 for m, a in enumerate(c["alternates"], 1)]}
                 for c in candidates[n::VERIFIERS]]
        (work / f"ver_{n + 1}.json").write_text(json.dumps(batch, ensure_ascii=False, indent=1), encoding="utf-8")
    (work / "candidates.json").write_text(json.dumps({"candidates": candidates, "dropped": dropped},
                                                     ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"코드 검사 통과 {len(candidates)}, 탈락 {len(dropped)}: {dict(Counter(d['why'] for d in dropped))}")
    print("다른 정답 후보가 있는 문항", sum(bool(c["alternates"]) for c in candidates))


def finalize(work, result_path):
    data = json.loads((work / "candidates.json").read_text(encoding="utf-8"))
    result = build_v3.result_of(result_path)
    verdicts = {v["slot"]: v for v in result["verdicts"]}
    audits = {a["slot"]: a for a in result["audit"]["decisions"]}
    flags = ("transcribed", "answerable", "standalone", "unambiguous", "natural")
    passed, rejected = [], Counter()
    for c in data["candidates"]:
        verdict, audit = verdicts.get(c["slot"]), audits.get(c["slot"])
        if not verdict or not all(verdict.get(f) is True for f in flags):
            rejected["검수 탈락"] += 1
        elif not audit or audit.get("decision") != "keep":
            rejected["총괄 탈락"] += 1
        else:
            passed.append((c, verdict))
    rng = random.Random(SEED)
    rng.shuffle(passed)
    want, chosen, left = quotas(TARGET), [], []
    taken = Counter()
    for c, verdict in passed:
        if taken[c["topic"]] < want[c["topic"]]:
            taken[c["topic"]] += 1
            chosen.append((c, verdict))
        else:
            left.append((c, verdict))
    chosen += left[:max(0, TARGET - len(chosen))]  # 몫이 모자란 주제는 남은 문항에서 무작위로 채운다
    items = []
    for c, verdict in sorted(chosen, key=lambda x: x[0]["slot"]):
        refused = set(audits[c["slot"]].get("reject_alts", []))
        yes = {a["alt"] for a in verdict.get("alternates", []) if a.get("answers") is True} - refused
        added = [{"page": a["page"], "rider": a["rider"], "text": a["text"], "added_by": "verifier+audit"}
                 for m, a in enumerate(c["alternates"], 1) if f"A{m}" in yes]
        keys = ("slot", "page", "topic", "rider", "rider_specified", "two_part", "situation", "ending", "question",
                "evidence", "answer")
        items.append({"id": c["slot"], **{k: c[k] for k in keys}, "evidences": c["evidences"] + added,
                      "human_review": None})
    OUT.mkdir(exist_ok=True)
    (OUT / "set.json").write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    (OUT / "build_log.json").write_text(json.dumps({**data, "verdicts": list(verdicts.values()),
                                                    "audit": result["audit"]}, ensure_ascii=False), encoding="utf-8")
    print(f"감사 통과 {len(passed)} -> 최종 {len(items)} | 제외 {dict(rejected)}")
    print("주제(목표 -> 실제)", {k: (want[k], sum(i['topic'] == k for i in items)) for k in want})
    lengths = sorted(len(i["question"]) for i in items)
    print(f"글자 수 중앙값 {lengths[len(lengths) // 2]} | 특약 지정 {sum(i['rider_specified'] for i in items)} | "
          f"두 가지 {sum(i['two_part'] for i in items)} | 정답 위치 2곳 이상 {sum(len(i['evidences']) > 1 for i in items)}")


if __name__ == "__main__":
    step, work = sys.argv[1], Path(sys.argv[2])
    if step == "prepare":
        prepare(work)
    else:
        {"supplement": supplement, "check": check, "finalize": finalize}[step](work, sys.argv[3])
