"""candidates.json에서 검수용 30문항을 골라 review_set.json과 review.html을 만든다.

실행: .venv\\Scripts\\python.exe -I -X utf8 eval\\make_review.py
"""
import base64
import html
import json
import random
import sys
from collections import Counter
from pathlib import Path

import pymupdf

EVAL = Path(__file__).resolve().parent
sys.path.insert(0, str(EVAL))
import build_eval  # noqa: E402

COUNT = 30


def pick(candidates):
    """검사 모델이 통과시킨 문항 중 30개. 표 문항과 정답 위치가 여러 곳인 문항은 모두 넣는다."""
    passed = [c for c in candidates if c["check"]["verdict"] == "pass"]
    must = [c for c in passed if c["stratum"] == "appendix_table" or len(c["evidences"]) > 1]
    rest = [c for c in passed if c not in must]
    random.Random(build_eval.SEED).shuffle(rest)
    chosen = (must + rest)[:COUNT]
    # 직접 확인이 특히 필요한 문항을 앞에 둔다
    return sorted(chosen, key=lambda c: (c["stratum"] != "appendix_table", len(c["evidences"]) == 1, c["slot"]))


def same_line_groups(boxes):
    """search_for는 한 번의 일치도 낱말마다 여러 상자로 돌려준다. 같은 줄에서 이어진 상자를 하나로 묶는다."""
    groups = []
    for box in boxes:
        last = groups[-1][-1] if groups else None
        if last is not None and abs(box.y0 - last.y0) < 3 and -3 <= box.x0 - last.x1 < 25:
            groups[-1].append(box)
        else:
            groups.append([box])
    return groups


def page_image(source, page_number, evidence):
    """근거 줄을 노란색으로 표시한 쪽 그림. 근거가 다음 쪽으로 이어지면 두 쪽을 보여 준다."""
    images, marked = [], 0
    for number in (page_number, page_number + 1):
        copy = pymupdf.open()
        copy.insert_pdf(source, from_page=number - 1, to_page=number - 1)
        page, found = copy[0], 0
        hits = [(line.strip(), same_line_groups(page.search_for(line.strip()))) for line in evidence.split("\n")
                if len(line.strip()) >= 2]
        # 쪽에서 한 번만 나오는 긴 줄을 기준점으로 삼는다. 반복되는 줄은 기준점에서 가장 가까운 곳만 칠한다.
        anchors = [groups[0][0] for line, groups in hits if len(line) >= 6 and len(groups) == 1]
        for line, groups in hits:
            if not groups:
                continue
            if anchors and len(groups) > 1:
                groups = [min(groups, key=lambda g: min(abs(g[0].y0 - a.y0) + 0.2 * abs(g[0].x0 - a.x0)
                                                        for a in anchors))]
            elif not anchors and len(line) < 6:
                continue
            for group in groups:
                for box in group:
                    page.add_highlight_annot(box)
                found += 1
        if number == page_number or found >= 2:
            images.append((number, base64.b64encode(page.get_pixmap(dpi=80).tobytes("png")).decode()))
            marked += found
    return images, marked


def card(number, c, source):
    esc = html.escape
    images, marked = page_image(source, c["page"], c["evidence"])
    tags = [c["rider"], f"{c['page']}쪽", build_eval.TYPES[c["type"]].split(":")[0],
            "특약 지정" if c["rider_specified"] else "특약 미지정"]
    places = "".join(f"<li>{esc(p['rider'])} · {p['page']}쪽 (일치 {p['coverage']:.2f})</li>" for p in c["evidences"])
    pictures = "".join(f'<img loading="lazy" alt="원문 {n}쪽" src="data:image/png;base64,{data}">' for n, data in images)
    return f"""<article data-id="{c['slot']}">
 <h2>{number}. {esc(c['question'])}</h2>
 <p class="tags">{' · '.join(map(esc, tags))} · {c['slot']}</p>
 <div class="cols"><div>
  <h3>정답 근거</h3><pre>{esc(c['evidence'])}</pre>
  <h3>정답으로 인정하는 위치 {len(c['evidences'])}곳</h3><ul>{places}</ul>
  <details><summary>생성 모델이 적은 답 (판단한 뒤에 열기)</summary><p>{esc(c['answer'])}</p></details>
  <div class="verdict">
   <label><input type="radio" name="v-{c['slot']}" value="pass"> 통과</label>
   <label><input type="radio" name="v-{c['slot']}" value="revise"> 수정 필요</label>
   <label><input type="radio" name="v-{c['slot']}" value="reject"> 제외</label>
  </div>
  <textarea id="memo-{c['slot']}" placeholder="수정 필요·제외라면 이유"></textarea>
 </div><div><p class="tags">원문 (노란 표시 {marked}곳, 표시가 빠진 줄이 있을 수 있음)</p>{pictures}</div></div>
</article>"""


TEMPLATE = """<!doctype html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>평가 문항 검수</title>
<style>
 body{margin:0 auto;max-width:1200px;padding:14px 16px 90px;font-family:"Malgun Gothic",sans-serif;background:#f4f5f7;color:#1c1e21;line-height:1.6}
 .guide,article{background:#fff;border:1px solid #ddd;border-radius:8px;padding:14px 18px;margin-bottom:14px}
 article.done{border-color:#2f8f5b}
 h1{font-size:21px;margin:0 0 8px} h2{font-size:17px;margin:0} h3{font-size:14px;margin:12px 0 4px}
 .tags{color:#55606b;font-size:13px;margin:4px 0}
 .cols{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:16px}
 pre{white-space:pre-wrap;word-break:break-all;background:#fff8d6;border-radius:6px;padding:10px;font-family:inherit;font-size:14px;margin:0}
 img{width:100%;border:1px solid #ddd;margin-bottom:6px}
 .verdict{display:flex;gap:18px;margin:12px 0 6px;font-weight:bold} textarea{width:100%;box-sizing:border-box;height:54px;font:inherit}
 footer{position:fixed;left:0;right:0;bottom:0;background:#fff;border-top:1px solid #ccc;padding:10px 16px;display:flex;gap:14px;align-items:center;justify-content:center;flex-wrap:wrap}
 button{font:inherit;padding:6px 14px} #output{width:min(700px,90vw);height:40px}
 @media (max-width:820px){.cols{grid-template-columns:1fr}}
</style></head><body>
<div class="guide"><h1>평가 문항 검수 (__COUNT__개)</h1>
<p>문항마다 아래 네 가지를 확인하고, 하나라도 아니면 <b>수정 필요</b> 또는 <b>제외</b>를 고르세요.</p>
<ol><li><b>질문만 읽고</b> 무엇을 묻는지 알 수 있나?</li>
<li><b>노란 근거만 읽고</b> 답할 수 있나? 조건이나 예외가 빠지지 않았나?</li>
<li><b>답이 하나로 정해지나?</b> 특약 미지정 질문은 인정 위치 어느 것을 봐도 같은 답이어야 합니다.</li>
<li>고객이나 상담원이 <b>실제로 할 법한 질문</b>인가?</li></ol>
<p>앞쪽에는 표 문항과 정답 위치가 여러 곳인 문항을 놓았습니다. 모두 Sonnet이 만들고 Opus가 통과시킨 초안이며,
아직 사람의 확인을 받지 않았습니다. 대회 질문은 사용하지 않았습니다. 선택은 이 브라우저에 자동 저장됩니다.</p></div>
__CARDS__
<footer><b id="progress"></b><button id="download">검수 결과 저장 (review_result.json)</button><button id="show">결과 글로 보기</button><label>저장한 결과 불러오기 <input type="file" id="load" accept=".json,application/json"></label><textarea id="output" hidden></textarea></footer>
<script>
const KEY = "eval-review-__SEED__";
const cards = [...document.querySelectorAll("article")];
let saved = {};
try { saved = JSON.parse(localStorage.getItem(KEY)) || {}; } catch (e) {}
function result() {
  return cards.map(a => ({id: a.dataset.id,
    verdict: a.querySelector("input:checked")?.value || "",
    memo: a.querySelector("textarea").value.trim()}));
}
function update() {
  const rows = result();
  cards.forEach((a, i) => a.classList.toggle("done", !!rows[i].verdict));
  document.getElementById("progress").textContent = rows.filter(r => r.verdict).length + " / " + rows.length + " 검수";
  try { localStorage.setItem(KEY, JSON.stringify(Object.fromEntries(rows.map(r => [r.id, r])))); } catch (e) {}
}
function apply(a, row) {
  const radio = [...a.querySelectorAll("input[type=radio]")].find(r => r.value === row.verdict);
  if (radio) radio.checked = true;
  a.querySelector("textarea").value = row.memo || "";
}
function load(rows) {
  const byId = Object.fromEntries(rows.map(r => [r.id, r]));
  for (const a of cards) if (byId[a.dataset.id] && (byId[a.dataset.id].verdict || byId[a.dataset.id].memo)) apply(a, byId[a.dataset.id]);
  update();
}
for (const a of cards) {
  if (saved[a.dataset.id]) apply(a, saved[a.dataset.id]);
  a.addEventListener("input", update);
}
document.getElementById("load").onchange = async e => {
  const file = e.target.files[0];
  if (!file) return;
  try { load(JSON.parse(await file.text())); }
  catch (error) { document.getElementById("progress").textContent = "불러오지 못함: 검수 결과 JSON 파일이 아닙니다."; }
};
document.getElementById("download").onclick = () => {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([JSON.stringify(result(), null, 1)], {type: "application/json"}));
  link.download = "review_result.json";
  link.click();
};
document.getElementById("show").onclick = () => {
  const box = document.getElementById("output");
  box.hidden = false; box.value = JSON.stringify(result()); box.select();
};
update();
</script></body></html>
"""


def main():
    data = json.loads((EVAL / "candidates.json").read_text(encoding="utf-8"))
    chosen = pick(data["candidates"])
    keys = ("slot", "page", "stratum", "type", "rider", "rider_specified", "question", "evidence", "answer",
            "evidences", "lexical_overlap")
    items = [{"id": c["slot"], **{k: c[k] for k in keys if k != "slot"}, "human_review": None} for c in chosen]
    (EVAL / "review_set.json").write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")

    source = pymupdf.open(build_eval.PDF)
    cards = "\n".join(card(n, c, source) for n, c in enumerate(chosen, 1))
    page = TEMPLATE.replace("__COUNT__", str(len(chosen))).replace("__SEED__", str(build_eval.SEED))
    (EVAL / "review.html").write_text(page.replace("__CARDS__", cards), encoding="utf-8")

    print("선택", len(chosen), dict(Counter(c["stratum"] for c in chosen)))
    print("유형", dict(Counter(c["type"] for c in chosen)))
    print("특약 지정", sum(c["rider_specified"] for c in chosen), "| 정답 위치 2곳 이상", sum(len(c["evidences"]) > 1 for c in chosen))
    overlaps = sorted(c["lexical_overlap"] for c in chosen)
    print("질문-근거 단어 겹침 중앙값", overlaps[len(overlaps) // 2], "| 0.4 초과", sum(o > 0.4 for o in overlaps))
    for n, c in enumerate(chosen, 1):
        print(n, c["slot"], c["stratum"], len(c["evidences"]), "곳 |", c["question"])
        if len(c["evidences"]) > 1:
            print("     ", [(p["rider"][:8], p["page"]) for p in c["evidences"]])


if __name__ == "__main__":
    main()
