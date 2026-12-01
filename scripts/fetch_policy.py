"""대회 약관 PDF를 lab/data/policy.pdf 로 받고, 지금까지 작업한 파일과 같은지 확인한다.

실행 (프로젝트 루트에서):  .venv\\Scripts\\python.exe -I -X utf8 scripts\\fetch_policy.py
표준 라이브러리와 curl만 쓴다 (Windows 10 이상에는 curl이 있다).
"""
import hashlib
import subprocess
import sys
from pathlib import Path

URL = "https://rag-contest.asmr-cove.workers.dev/files/policy.pdf"
SHA256 = "01d85095a0c829522d5582093632f7686cb72e7fe7ecc25d5c650a3a65b573f7"
TARGET = Path(__file__).resolve().parent.parent / "lab" / "data" / "policy.pdf"


def main():
    if not TARGET.exists():
        TARGET.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["curl", "-sS", "-f", "-L", "-o", str(TARGET), URL], check=True)
    actual = hashlib.sha256(TARGET.read_bytes()).hexdigest()
    if actual != SHA256:
        sys.exit(f"약관 파일이 다릅니다. 기대 {SHA256}\n실제 {actual}\n"
                 "대회 자료가 바뀌었는지 확인하세요. 파일이 다르면 청크와 평가셋의 결과가 달라집니다.")
    print(f"확인 완료: {TARGET}")


if __name__ == "__main__":
    main()
