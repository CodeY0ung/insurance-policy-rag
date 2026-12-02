"""Run 21: 청킹 상한 측정. 질문마다 (가) 현재 제출 창의 최고 담김 비율, (나) 500자 이하 연속 창의 최고 담김 비율(상한).
API·GPU 없이 실행한다. 대회 질문 파일은 읽지 않는다. 실행: .venv\Scripts\python.exe -I -X utf8 eval\chunk_ceiling.py
"""
import json
import sys
from pathlib import Path

EVAL = Path(__file__).resolve().parent
ROOT = EVAL.parent
sys.path.insert(0, str(ROOT / "contest"))
sys.path.insert(0, str(EVAL))
import pipeline  # noqa: E402
import scorer  # noqa: E402
import tree  # noqa: E402

SETS = {"v4": EVAL / "v4" / "set.json", "image_tune": EVAL / "v3" / "image_tune.json", "dev": EVAL / "v2" / "dev.json"}
MAX = tree.MAX_CHARS


def current_windows():
    """현재 구성이 낼 수 있는 모든 제출 창: 트리 단위의 창(표 행 포함) + 안전망 500자 청크."""
    windows = []
    for unit in tree.units(True):
        for w in unit["windows"]:
            windows.append({"text": w["text"], "rider": w["rider"], "page": w["page"]})
    chunks = pipeline.make_chunks({**pipeline.BASE, "clean": False})
    for c in chunks:
        windows.append({"text": c["text"][:MAX], "rider": c["rider"], "page": c["page"]})
    return windows


def all_spans():
    """상한용: 구역 안의 모든 연속 줄 구간 중 500자 이하인 것 (구역 경계는 넘지 않는다)."""
    spans = []
    for block in tree.blocks():
        atoms = block["atoms"]
        for i in range(len(atoms)):
            text = ""
            for j in range(i, len(atoms)):
                text = text + ("\n" if text else "") + atoms[j]["text"]
                if len(text) > MAX:
                    break
                spans.append({"text": text, "rider": block["rider"], "page": atoms[i]["page"],
                              "page_end": atoms[j]["page"]})
    return spans


def best(item, windows, near):
    """정답 근거(여러 개면 가장 높은 것)를 가장 많이 담은 창의 비율. near: 정답 쪽 ±1쪽 안의 창만 본다."""
    top, top_text = 0.0, ""
    for ev in item["evidences"]:
        page = int(ev.get("page") or 0)
        for w in windows:
            if near and not (page - 1 <= w["page"] <= page + 1):
                continue
            if item.get("rider_specified") and w["rider"] != ev["rider"]:
                continue
            c = scorer.coverage(ev["text"], w["text"])
            if c > top:
                top, top_text = c, w["text"]
    return top, top_text


def main():
    cur, spans = current_windows(), all_spans()
    print(f"현재 제출 창 {len(cur)}개, 상한용 연속 구간 {len(spans)}개", flush=True)
    summary, detail = {}, {}
    for name, path in SETS.items():
        items = json.loads(path.read_text(encoding="utf-8"))
        rows = []
        for item in items:
            c, _ = best(item, cur, near=True)
            u, utext = best(item, spans, near=True)
            rows.append({"id": item["id"], "cur": c, "upper": max(u, c), "page": item["evidences"][0].get("page"),
                         "kind_hint": item.get("stratum")})
        n = len(rows)
        cur_hit = sum(r["cur"] >= 0.7 for r in rows)
        up_hit = sum(r["upper"] >= 0.7 for r in rows)
        gap = [r for r in rows if r["upper"] >= 0.7 and r["cur"] < 0.7]
        both_miss = [r for r in rows if r["upper"] < 0.7]
        summary[name] = {"n": n, "현재 창으로 적중 가능": cur_hit, "상한으로 적중 가능": up_hit, "차이 문항": len(gap),
                         "상한도 미적중": len(both_miss), "평균 담김 현재": sum(r["cur"] for r in rows) / n,
                         "평균 담김 상한": sum(r["upper"] for r in rows) / n}
        detail[name] = {"gap": gap, "both_miss": both_miss}
        print(name, json.dumps(summary[name], ensure_ascii=False), flush=True)
        print("  차이 문항:", [(r["id"], round(r["cur"], 2), round(r["upper"], 2)) for r in gap], flush=True)
        print("  상한도 미적중:", [(r["id"], round(r["upper"], 2)) for r in both_miss], flush=True)
    (EVAL / "runs" / "chunk_ceiling.json").write_text(json.dumps({"summary": summary, "detail": detail}, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
