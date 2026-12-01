"""실습 4~5 비교 화면: hybrid_compare.html, rerank_compare.html (과 rerank_scores.json).

실행:  .venv\\Scripts\\python.exe -I -X utf8 lab\\compare_search.py
"""
import html
import json
import sys
import time
from pathlib import Path

LAB = Path(__file__).resolve().parent
sys.path.insert(0, str(LAB))
import search  # noqa: E402

STYLE = """<style>
 body{margin:0;padding:14px 16px;font-family:"Malgun Gothic",sans-serif;background:#f4f5f7;color:#1c1e21;line-height:1.55}
 h1{font-size:20px;margin:0 0 6px} h2{font-size:15px;margin:18px 0 6px}
 .cols{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px} @media (max-width:900px){.cols{grid-template-columns:1fr}}
 .col{background:#fff;border:1px solid #ddd;border-radius:6px;padding:8px;min-width:0} .col>b{font-size:13px}
 article{border:1px solid #d8dbe0;border-radius:5px;padding:6px;margin-top:6px;font-size:12px;overflow-wrap:anywhere}
 article small{color:#555;display:block} .only{border:2px solid #b45309}
 .scroll{overflow-x:auto} table{border-collapse:collapse;background:#fff;font-size:13px} th,td{border:1px solid #ddd;padding:5px 12px;text-align:left}
 .up{color:#157f3b;font-weight:bold} .down{color:#b42318;font-weight:bold}
</style>"""
COLORS = ["#fde68a", "#bfdbfe", "#bbf7d0", "#fbcfe8", "#ddd6fe", "#fed7aa", "#a5f3fc", "#e2e8f0"]


def page(title, body):
    return (f'<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, '
            f'initial-scale=1"><title>{title}</title>{STYLE}</head><body><h1>{title}</h1>{body}</body></html>')


def card(rank, item, extra="", style="", css=""):
    text = html.escape(" ".join(item["text"].split()))
    return (f'<article class="{css}" style="{style}"><b>{rank}위 {item["chunk_id"]}</b> {extra}<small>p.{item["page"]} '
            f'{html.escape(item["clause"] or "(조항 없음)")} · 점수 {item["score"]:.4f}</small>{text}</article>')


def hybrid_page(questions):
    names = [("Vector", search.vector_search), ("BM25", search.bm25_search), ("Hybrid", search.hybrid_search)]
    sections = ["<p>색이 같은 카드는 두 가지 이상의 방식에 함께 나온 청크입니다. 주황 테두리는 BM25의 Top-5에만 나온 청크입니다.</p>"]
    for q in questions:
        results = {name: function(q["question"], 5) for name, function in names}
        seen = {}
        for rows in results.values():
            for item in rows:
                seen[item["chunk_id"]] = seen.get(item["chunk_id"], 0) + 1
        shared = [i for i, n in seen.items() if n > 1]
        color = {i: COLORS[n % len(COLORS)] for n, i in enumerate(shared)}
        others = {c["chunk_id"] for name in ("Vector", "Hybrid") for c in results[name]}
        columns = []
        for name, rows in results.items():
            cards = [card(n, c, style=f"background:{color[c['chunk_id']]}" if c["chunk_id"] in color else "",
                          css="only" if name == "BM25" and c["chunk_id"] not in others else "")
                     for n, c in enumerate(rows, 1)]
            columns.append(f'<div class="col"><b>{name}</b>{"".join(cards) or "<p>결과 없음</p>"}</div>')
        sections.append(f'<h2>{q["id"]} {html.escape(q["question"])}{"" if q["in_policy"] else " (약관 밖)"}</h2>'
                        f'<div class="cols">{"".join(columns)}</div>')
    (LAB / "hybrid_compare.html").write_text(page("하이브리드 검색 비교", "".join(sections)), encoding="utf-8")


def score_chart(rows):
    low = min(r["top1"] for r in rows) - 0.5
    high = max(r["top1"] for r in rows) + 0.5
    x = lambda v: 60 + (v - low) / (high - low) * 640
    parts = ['<svg viewBox="0 0 760 120" role="img" aria-label="질문별 리랭커 1위 점수" style="width:100%;max-width:760px;background:#fff">']
    for label, inside, y, fill in (("약관 안", True, 34, "#1d4ed8"), ("약관 밖", False, 74, "#b45309")):
        parts.append(f'<text x="8" y="{y + 4}" font-size="12">{label}</text><line x1="60" y1="{y}" x2="700" y2="{y}" stroke="#ccc"/>')
        for r in rows:
            if r["in_policy"] is inside:
                parts.append(f'<circle cx="{x(r["top1"]):.1f}" cy="{y}" r="5" fill="{fill}"><title>{r["id"]} {r["top1"]:.2f}</title></circle>'
                             f'<text x="{x(r["top1"]):.1f}" y="{y - 9}" font-size="9" text-anchor="middle">{r["id"]}</text>')
    for tick in range(int(low), int(high) + 1):
        parts.append(f'<text x="{x(tick):.1f}" y="108" font-size="10" text-anchor="middle">{tick}</text>')
    return "".join(parts) + "</svg>"


def rerank_page(questions):
    names = [("Vector", search.vector_search), ("Hybrid", search.hybrid_search), ("Hybrid+Rerank", search.retrieve)]
    for _, function in names:
        function("준비", 5)  # 모델 읽는 시간을 평균에서 뺀다
    spent = {name: [] for name, _ in names}
    rows, sections = [], []
    for q in questions:
        results = {}
        for name, function in names:
            start = time.perf_counter()
            results[name] = function(q["question"], 5)
            spent[name].append(time.perf_counter() - start)
        rows.append({"id": q["id"], "in_policy": q["in_policy"], "top1": results["Hybrid+Rerank"][0]["score"]})
        columns, previous = [], None
        for name, found in results.items():
            before = {c["chunk_id"]: n for n, c in enumerate(previous, 1)} if previous else None
            cards = []
            for n, c in enumerate(found, 1):
                move = ""
                if before is not None:
                    old = before.get(c["chunk_id"])
                    if old is None:
                        move = '<span class="up">새로 진입</span>'
                    elif old != n:
                        move = f'<span class="{"up" if old > n else "down"}">{"↑" if old > n else "↓"}{abs(old - n)}</span>'
                cards.append(card(n, c, move))
            columns.append(f'<div class="col"><b>{name}</b>{"".join(cards)}</div>')
            previous = found
        sections.append(f'<h2>{q["id"]} {html.escape(q["question"])}{"" if q["in_policy"] else " (약관 밖)"}</h2>'
                        f'<div class="cols">{"".join(columns)}</div>')
    averages = {name: sum(v) / len(v) for name, v in spent.items()}
    table = "".join(f"<tr><th>{n}</th><td>{v * 1000:.0f}ms</td></tr>" for n, v in averages.items())
    body = (f'<div class="scroll"><table><tr><th>전략</th><th>질문당 평균 검색 시간</th></tr>{table}</table></div>'
            f'<p>순위 변화는 왼쪽 열의 Top-5와 비교한 것입니다.</p><h2>리랭커 1위 점수 분포</h2>'
            f'<div class="scroll">{score_chart(rows)}</div>{"".join(sections)}')
    (LAB / "rerank_compare.html").write_text(page("리랭킹 비교", body), encoding="utf-8")
    (LAB / "rerank_scores.json").write_text(json.dumps({"scores": rows, "seconds": averages}, indent=1), encoding="utf-8")
    return rows, averages


def main():
    questions = json.loads((LAB / "test_questions.json").read_text(encoding="utf-8"))
    hybrid_page(questions)
    rows, averages = rerank_page(questions)
    print("평균 검색 시간(ms):", {k: round(v * 1000) for k, v in averages.items()})
    for r in sorted(rows, key=lambda r: r["top1"]):
        print(f"  {r['id']} {'약관 안' if r['in_policy'] else '약관 밖'} 1위 점수 {r['top1']:.2f}")
    inside = min(r["top1"] for r in rows if r["in_policy"])
    outside = max(r["top1"] for r in rows if not r["in_policy"])
    if outside < inside:
        print(f"분리됨: 약관 밖 최댓값 {outside:.2f} < 약관 안 최솟값 {inside:.2f} -> 임계값 {round((outside + inside) / 2, 1)}")
    else:
        print(f"겹침: 약관 밖 최댓값 {outside:.2f} >= 약관 안 최솟값 {inside:.2f} -> 임계값 -3 유지")


if __name__ == "__main__":
    main()
