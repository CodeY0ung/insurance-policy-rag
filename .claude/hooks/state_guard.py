"""Stop 훅: 작업 파일이 STATE.md 보다 새로우면 종료를 한 번 막고 기록을 요청한다.

파일 수정 시각만 비교한다. 기록 내용이 맞는지는 검사하지 못한다.
파일 변경 없이 내린 결정도 감지하지 못한다.
"""
import json
import os
import sys
from pathlib import Path

WATCH_DIRS = ["lab", "contest", "eval", "scripts"]
WATCH_SUFFIXES = {".py", ".json", ".jsonl", ".html", ".md", ".txt"}
SKIP_PARTS = {"__pycache__", "chroma_db", "md", ".venv", "node_modules"}
RECORDS = ["docs/STATE.md", "docs/HISTORY.md"]


def newer_files(root, since):
    for name in WATCH_DIRS:
        for path in (root / name).rglob("*"):
            relative = path.relative_to(root)
            if SKIP_PARTS & set(relative.parts):
                continue
            if path.is_file() and path.suffix in WATCH_SUFFIXES and path.stat().st_mtime > since:
                yield relative.as_posix()


def main():
    payload = json.loads(sys.stdin.buffer.read().decode("utf-8") or "{}")
    if payload.get("stop_hook_active"):
        return 0  # 이미 한 번 막았으면 통과시켜 무한 반복을 피한다

    root = Path(os.environ.get("CLAUDE_PROJECT_DIR", ".")).resolve()
    records = [root / r for r in RECORDS]
    sys.stderr.reconfigure(encoding="utf-8")
    if not all(r.exists() for r in records):
        print("docs/STATE.md 또는 docs/HISTORY.md 가 없습니다.", file=sys.stderr)
        return 2

    changed = sorted(newer_files(root, min(r.stat().st_mtime for r in records)))
    if not changed:
        return 0
    print(f"기록보다 새로운 작업 파일 {len(changed)}개: {', '.join(changed[:5])}", file=sys.stderr)
    print("끝내기 전에 docs/HISTORY.md 에 항목을 추가하고 docs/STATE.md 를 갱신할 것.", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
