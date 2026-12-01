"""results.json 을 판정해 lab/parser_showdown.html 한 파일로 만든다.

실행: .venv\\Scripts\\python.exe -I -X utf8 lab\\parsers\\build_report.py
"""
import base64
import json
import re
import sys
from html import escape
from pathlib import Path

import pymupdf

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import metrics  # noqa: E402

ROOT = HERE.parent.parent
PDF = HERE.parent / "data" / "policy.pdf"
OUT = HERE.parent / "parser_showdown.html"
RESEARCH = ROOT / "docs" / "research" / "parser_research_raw.json"
CURLY = re.compile("[“”‘’]")
AMOUNT = "보험가입금액의"


def markdown_tables(text):
    """본문에 섞인 Markdown 표와 HTML 표를 화면 표시용 HTML 로 바꾼다."""
    tables = re.findall(r"<table\b.*?</table>", text or "", re.S | re.I)
    block = []
    for line in (text or "").split("\n") + [""]:
        if line.strip().startswith("|"):
            block.append(line.strip())
            continue
        if block:
            rows = [r.strip("|").split("|") for r in block if not re.fullmatch(r"[|\s:\-]+", r)]
            body = "".join(
                "<tr>" + "".join(
                    "<td>" + escape(re.sub(r"<br\s*/?>", "\n", c.strip())).replace("\n", "<br>") + "</td>"
                    for c in row
                ) + "</tr>"
                for row in rows
            )
            tables.append(f"<table>{body}</table>")
            block = []
    return tables


def evaluate(data, doc):
    pages = data["pages"]
    gold = {p: metrics.gold_pairs(doc[p - 1]) for p in pages}
    heads = {p: metrics.headings(doc[p - 1]) for p in pages}
    head_pairs = {p: metrics.heading_pairs(doc[p - 1]) for p in pages}
    raw_curly = sum(len(CURLY.findall(doc[p - 1].get_text())) for p in pages)
    raw_amount = metrics.squash(doc[77].get_text()).count(AMOUNT)
    totals = {"mid": sum(q["mid_word"] for v in gold.values() for q in v),
              "boundary": sum(not q["mid_word"] for v in gold.values() for q in v),
              "headings": sum(map(len, heads.values())),
              "heading_pairs": sum(map(len, head_pairs.values())), "curly": raw_curly, "amount": raw_amount}

    for result in data["results"].values():
        count = dict.fromkeys(["joined", "space", "newline", "missing_mid", "kept", "glued", "missing_boundary"], 0)
        found_heads = glued_heads = curly = footer = 0
        has_text = False
        for page in pages:
            value = result["pages"].get(str(page))
            if value is None:
                continue
            tables = value.get("tables") or []
            value["tables"] = tables or markdown_tables(value.get("text"))
            if value.get("text") is None:
                continue
            has_text = True
            output = metrics.normalize(value["text"])
            value["checks"] = []
            for pair in gold[page]:
                verdict, snippet = metrics.judge_pair(output, pair)
                if verdict == "missing":
                    verdict = "missing_mid" if pair["mid_word"] else "missing_boundary"
                count[verdict] += 1
                value["checks"].append({"label": pair["label"], "verdict": verdict, "got": snippet,
                                        "pattern": metrics.pair_pattern(pair)})
            found_heads += sum(metrics.heading_found(output, h) for h in heads[page])
            glued_heads += sum(metrics.heading_glued(output, h) for h in head_pairs[page])
            curly += len(CURLY.findall(value["text"]))
            footer += bool(metrics.FOOTER.search(value["text"]))
        times = [v["seconds"] for v in result["pages"].values() if v.get("seconds") is not None]
        page78 = result["pages"].get("78", {})
        result["metrics"] = None if not has_text else {
            **count, "headings": found_heads, "heading_glued": glued_heads, "curly": curly, "footer": footer,
            "amount": metrics.squash(page78.get("text")).count(AMOUNT),
        }
        result["seconds"] = sum(times) / len(times) if times else None
    return totals


def research_rows():
    data = json.loads(RESEARCH.read_text(encoding="utf-8"))
    claims = data["claims"]
    trusted_types = {"peer_reviewed", "preprint", "independent_benchmark", "official_docs", "official_repo"}
    ranked = []
    for f in data["final"]:
        best = {}
        for i in f["evidence_claim_ids"]:
            c = claims[i]
            ok = c["opened_page"] and (c["source_type"] in trusted_types
                                       or (c["source_type"] == "company_eng_blog" and c["reproducible"]))
            if ok and (c["url"] not in best or c["cred"] > best[c["url"]]["cred"]):
                best[c["url"]] = c
        top = sorted(best.values(), key=lambda c: -c["cred"])[:3]
        confidence = sum(c["cred"] for c in top) / 3
        ranked.append({
            "name": f["name"], "priority": round(f["fit"] * (0.6 + 0.4 * confidence / 100), 1),
            "fit": f["fit"], "confidence": round(confidence), "strengths": f["strengths"], "risks": f["risks"],
            "evidence": [{k: c[k] for k in ("cred", "source_type", "date", "url", "claim")} for c in top],
        })
    ranked.sort(key=lambda r: -r["priority"])
    return ranked, data["all_parsers"]


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    data = json.loads((HERE / "results.json").read_text(encoding="utf-8"))
    doc = pymupdf.open(PDF)
    totals = evaluate(data, doc)
    ranked, everything = research_rows()
    images = {p: base64.b64encode(doc[p - 1].get_pixmap(dpi=110).tobytes("png")).decode() for p in data["pages"]}
    payload = {**data, "totals": totals, "images": images, "research": ranked, "all": everything}
    text = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    template = (HERE / "template.html").read_text(encoding="utf-8")
    OUT.write_text(template.replace("__DATA__", text), encoding="utf-8")

    print("정답:", totals)
    header = "파서 | 이음 | 공백끼움 | 줄바꿈 | 못찾음 | 경계유지 | 붙음 | 못찾음 | 조제목 | 제목붙음 | 따옴표 | p78금액 | 바닥글쪽 | 초/쪽"
    print(header)
    for name, r in data["results"].items():
        m, s = r["metrics"], r["seconds"]
        speed = f"{s:.3f}" if s is not None else "-"
        if not m:
            print(f"{name} | (본문 없음) | {speed}")
            continue
        print(" | ".join(map(str, [name, m["joined"], m["space"], m["newline"], m["missing_mid"], m["kept"],
                                  m["glued"], m["missing_boundary"], m["headings"], m["heading_glued"], m["curly"], m["amount"],
                                  m["footer"], speed])))
    print("저장:", OUT)


if __name__ == "__main__":
    main()
