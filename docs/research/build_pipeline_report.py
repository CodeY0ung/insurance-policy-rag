"""파이프라인 조사 원본(JSON)에서 출처 표를 만들어 pipeline_report.html을 만든다.

실행: .venv\\Scripts\\python.exe -I -X utf8 docs\\research\\build_pipeline_report.py
"""
import html
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
TYPES = {"independent_benchmark": "독립 벤치마크", "peer_reviewed": "동료 심사 논문", "preprint": "사전 공개 논문",
         "official_repo": "공식 저장소", "official_docs": "공식 문서", "company_eng_blog": "기술 블로그",
         "community": "커뮤니티"}


def main():
    data = json.loads((HERE / "pipeline_research_raw.json").read_text(encoding="utf-8"))
    claims = {c["id"]: c for c in data["claims"]}
    used = {i for p in data["composed"]["pipelines"] for i in p["claim_ids"]}
    rows = []
    for c in sorted((claims[i] for i in used), key=lambda c: (-c["cred"], c["id"])):
        if not c["url"].startswith("https://"):
            raise ValueError(c["url"])
        kind = TYPES.get(c["source_type"], c["source_type"]) + (" (게시자 자체)" if c.get("self_interest") else "")
        url = html.escape(c["url"], quote=True)
        rows.append(f'<tr><td>{c["cred"]}</td><td>{html.escape(kind)}</td>'
                    f'<td>{html.escape(c["subject"])}<br><a href="{url}">{url}</a></td></tr>')
    page = (HERE / "pipeline_report.template.html").read_text(encoding="utf-8")
    page = page.replace("<!--COUNT-->", str(len(rows))).replace("<!--SOURCES-->", "\n".join(rows))
    (HERE / "pipeline_report.html").write_text(page, encoding="utf-8")
    print("sources", len(rows))


if __name__ == "__main__":
    main()
