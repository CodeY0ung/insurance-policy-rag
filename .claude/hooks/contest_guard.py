"""PostToolUse 훅: 수정한 .py 파일에 대회 규칙 위반 흔적이 있는지 검사한다.

잡는 것
  1) 질문 id 하드코딩 ("q017" 같은 문자열)
  2) 대회 질문 문장이 코드에 들어간 경우
  3) API 키가 코드에 들어간 경우
위반이면 exit 2 로 끝내 Claude에게 stderr 내용을 전달한다.
단순 문자열 검사이므로 모든 위반을 잡지는 못한다.
"""
import json
import os
import re
import sys
from pathlib import Path

QID = re.compile(r"""["']q(?:0\d\d|1\d\d|2[0-4]\d|250)["']""")
API_KEY = re.compile(r"sk-ant-[A-Za-z0-9_\-]{20,}")


def squash(text):
    return re.sub(r"\s+", "", text)


def contest_questions(root):
    path = root / "contest" / "submission_template.json"
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        items = data["results"] if isinstance(data, dict) else data
        return [squash(item["question"]) for item in items]
    except (ValueError, KeyError, TypeError):
        print("contest_guard: submission_template.json 을 읽지 못해 질문 문장 검사를 건너뜀", file=sys.stderr)
        return []


def main():
    payload = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    file_path = Path(payload.get("tool_input", {}).get("file_path", ""))
    if file_path.suffix != ".py" or not file_path.exists():
        return 0

    root = Path(os.environ.get("CLAUDE_PROJECT_DIR", ".")).resolve()
    resolved = file_path.resolve()
    if not resolved.is_relative_to(root):
        return 0
    if resolved.relative_to(root).parts[0] in {".claude", ".venv"}:
        return 0

    code = resolved.read_text(encoding="utf-8", errors="replace")
    problems = []
    for number, line in enumerate(code.splitlines(), 1):
        if QID.search(line):
            problems.append(f"{number}행: 질문 id가 문자열로 들어 있음")
        if API_KEY.search(line):
            problems.append(f"{number}행: API 키가 코드에 들어 있음")

    compact = squash(code)
    hits = sum(1 for q in contest_questions(root) if len(q) >= 12 and q in compact)
    if hits:
        problems.append(f"대회 질문 문장 {hits}개가 코드에 들어 있음")

    if not problems:
        return 0
    sys.stderr.reconfigure(encoding="utf-8")
    print(f"[대회 규칙 검사] {resolved.relative_to(root)}", file=sys.stderr)
    for problem in problems:
        print(f"  - {problem}", file=sys.stderr)
    print("docs/SPEC.md의 '대회 규칙'을 확인하고 수정할 것.", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
