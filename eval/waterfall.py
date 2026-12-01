"""단계별 실패 진단: 놓친 문항이 처음 막힌 단계를 하나씩 붙인다.

  .venv\\Scripts\\python.exe -I -X utf8 eval\\waterfall.py <dev|image_tune>
단계: 파싱(파서 글을 어떻게 500자로 잘라도 근거를 못 담음) -> 청킹(색인의 어떤 제출 글도 못 담음)
      -> 1차 검색(후보에 없음) -> 리랭킹(후보에 있으나 Top-5 밖) / Top-5 안이면 1위 또는 2~5위
구성은 eval/tree_eval.py의 A(현재 채택)와 B~G(문서 트리)다. 최종 확인용과 image_confirm은 읽지 않는다.
"""
import json
import sys
from functools import lru_cache
from pathlib import Path

EVAL = Path(__file__).resolve().parent
ROOT = EVAL.parent
sys.path.insert(0, str(EVAL))
sys.path.insert(0, str(ROOT / "contest"))
import tune  # noqa: E402
import tree_eval  # noqa: E402
import pipeline  # noqa: E402
import scorer  # noqa: E402
import tree  # noqa: E402
import tree_pipeline  # noqa: E402
import build_eval  # noqa: E402

SETS = {"dev": EVAL / "v2" / "dev.json", "image_tune": EVAL / "v3" / "image_tune.json"}
STAGES = ["파싱", "청킹", "1차 검색", "리랭킹", "2~5위", "1위"]


@lru_cache(maxsize=None)
def parsed_page(parser, number):
    if parser == "markdown":
        return dict(pipeline.raw_pages()).get(number, "")
    return "\n".join(a["text"] for block in tree.blocks() for a in block["atoms"] if a["page"] == number)


def parse_holds(item, parser):
    """이 파서의 글을 가장 유리하게 500자로 잘랐을 때 근거를 담을 수 있는가 (앞뒤 쪽까지 이어서 본다)."""
    starts = pipeline.rider_starts()
    for evidence in item["evidences"]:
        pages = [p for p in (evidence["page"] - 1, evidence["page"], evidence["page"] + 1) if 1 <= p <= 294]
        if item["rider_specified"]:
            pages = [p for p in pages if build_eval.rider_of(p, starts) == evidence["rider"]]
        text = "\n".join(parsed_page(parser, p) for p in pages)
        for start in range(0, max(1, len(text) - 400), 20):
            if scorer.is_hit(evidence["text"], text[start:start + 500]):
                return True
    return False


def stages(system, items, ranks, is_tree, parsers):
    everything = system.all_windows() if is_tree else system.chunks
    result, channels = {}, {"벡터 상위 20": 0, "BM25 상위 20": 0}
    for item in items:
        rank = ranks[item["id"]]
        if rank:
            result[item["id"]] = "1위" if rank == 1 else "2~5위"
            continue
        if not tree_eval.holds(item, everything):
            result[item["id"]] = "청킹" if any(parse_holds(item, p) for p in parsers) else "파싱"
            continue
        ids = system.pool(item["question"]) if is_tree else system.candidates(item["question"], 20)
        candidates = [w for n in ids for w in system.chunks[n]["windows"]] if is_tree else [system.chunks[n] for n in ids]
        result[item["id"]] = "리랭킹" if tree_eval.holds(item, candidates) else "1차 검색"
    for item in items:  # 필터를 적용한 검색 방식별 상위 20개에 정답을 담은 단위가 있는가
        allowed = system.named_riders(item["question"])
        for name, method in (("벡터 상위 20", system.vector), ("BM25 상위 20", system.keyword)):
            ranked = method(item["question"], len(system.chunks) if allowed else 20)
            if allowed:
                ranked = [i for i in ranked if system.chunks[i]["rider"] in allowed][:20]
            found = [w for n in ranked for w in system.chunks[n]["windows"]] if is_tree else [system.chunks[n] for n in ranked]
            channels[name] += tree_eval.holds(item, found)
    return result, channels


def main(set_name):
    items = json.loads(SETS[set_name].read_text(encoding="utf-8"))
    cache_path = tree_eval.CACHE_PATH
    cache = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else tune.read_cache()
    selected = json.loads((EVAL / "runs" / "tuning.json").read_text(encoding="utf-8"))["selected"]
    rows, options = [], {}
    for name, change in [("A 현재 채택 구성", None)] + tree_eval.STEPS:
        if change is None:
            system, config, parsers = pipeline.Pipeline(**selected), selected, ("markdown",)
        else:
            options = {**options, **change}
            system, config = tree_pipeline.TreePipeline(**options), dict(options)
            parsers = ("tree", "markdown") if options.get("safety_net") else ("tree",)
        summary = tree_eval.run(system, items, cache)
        summary["units"] = len(system.chunks)
        stage, channels = stages(system, items, summary["ranks"], change is not None, parsers)
        row = {"name": name, "config": config, **summary, "stage_of": stage,
               "stages": {s: sum(v == s for v in stage.values()) for s in STAGES}, "channels": channels}
        print(f"{name}: MRR@5 {row['mrr@5']:.4f}  Hit@1 {row['hit@1']:.4f}  Hit@5 {row['hit@5']:.4f} | {row['stages']} | "
              f"{channels}", flush=True)
        if rows:
            for label, base in (("vs_prev", rows[-1]), ("vs_A", rows[0])):
                row[label] = c = tree_eval.compare(items, row, base)
                print(f"    {'직전' if label == 'vs_prev' else 'A'} 대비 {c['delta']:+.4f} [{c['ci'][0]:+.4f}, "
                      f"{c['ci'][1]:+.4f}] 새로 맞힘 {c['gained']} / 새로 틀림 {c['lost']} -> {c['decision']}", flush=True)
        rows.append(row)
        cache_path.write_text(json.dumps(cache), encoding="utf-8")
        (EVAL / "runs" / f"waterfall_{set_name}.json").write_text(json.dumps(rows, ensure_ascii=False, indent=1),
                                                                 encoding="utf-8")
    for key in ("stratum", "type", "style", "two_part", "rider_specified"):
        print(f"\n{key}별 MRR@5 (문항 수) A / B / E / G")
        for value in sorted({str(i[key]) for i in items}):
            ids = [i["id"] for i in items if str(i[key]) == value]
            scores = [sum(tune.rr(rows[n]["ranks"][k]) for k in ids) / len(ids) for n in (0, 1, 4, 6)]
            print(f"  {value} ({len(ids)}): " + " / ".join(f"{s:.3f}" for s in scores))


if __name__ == "__main__":
    main(sys.argv[1])
