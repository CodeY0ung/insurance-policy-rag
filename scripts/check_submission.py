"""submission.json 형식 검사.

사용: python scripts/check_submission.py <submission.json> <submission_template.json>
"""
import json
import sys
from collections import Counter
from pathlib import Path

MAX_BYTES = 3 * 1000 * 1000  # 3MB 해석이 모호해 더 엄격한 쪽을 쓴다
MAX_CONTEXTS = 5
MAX_CHARS = 500
SHORT_CHARS = 150


def load_results(path):
    data = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    return data["results"]


def check(submission_path, template_path):
    errors, warnings = [], []

    size = Path(submission_path).stat().st_size
    if size > MAX_BYTES:
        errors.append(f"파일 크기 {size:,}바이트: 3MB 초과")

    results = load_results(submission_path)
    expected = {r["id"]: r["question"] for r in load_results(template_path)}
    ids = [r.get("id") for r in results]

    duplicated = [i for i, n in Counter(ids).items() if n > 1]
    if duplicated:
        errors.append(f"중복 id {len(duplicated)}개: {duplicated[:5]}")
    missing = sorted(set(expected) - set(ids))
    if missing:
        errors.append(f"누락 id {len(missing)}개: {missing[:5]}")
    unknown = [i for i in ids if i not in expected]
    if unknown:
        errors.append(f"템플릿에 없는 id {len(unknown)}개: {unknown[:5]}")

    short = total = repeated = 0
    for r in results:
        qid, contexts = r.get("id"), r.get("contexts")
        if qid in expected and r.get("question") != expected[qid]:
            errors.append(f"{qid}: question이 템플릿과 다름")
        if not isinstance(contexts, list) or not all(isinstance(c, str) for c in contexts):
            errors.append(f"{qid}: contexts가 문자열 목록이 아님")
            continue
        if len(contexts) > MAX_CONTEXTS:
            errors.append(f"{qid}: contexts {len(contexts)}개 (최대 5)")
        elif len(contexts) < MAX_CONTEXTS:
            warnings.append(f"{qid}: contexts {len(contexts)}개 (5개를 채울 수 있음)")
        if len(set(contexts)) < len(contexts):
            repeated += 1
        for rank, text in enumerate(contexts, 1):
            total += 1
            if not text.strip():
                errors.append(f"{qid} {rank}위: 빈 문자열")
            elif len(text) > MAX_CHARS:
                errors.append(f"{qid} {rank}위: {len(text)}자 (최대 500)")
            elif len(text) < SHORT_CHARS:
                short += 1

    if short:
        warnings.append(f"150자 미만 passage {short}/{total}개")
    if repeated:
        warnings.append(f"같은 passage가 중복된 질문 {repeated}개")
    return errors, warnings


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) != 3:
        print(__doc__)
        return 2
    errors, warnings = check(sys.argv[1], sys.argv[2])
    for title, items in (("오류", errors), ("경고", warnings)):
        print(f"{title} {len(items)}건")
        for item in items[:20]:
            print(f"  - {item}")
        if len(items) > 20:
            print(f"  ... 외 {len(items) - 20}건")
    print("형식 검사 실패" if errors else "형식 검사 통과")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
