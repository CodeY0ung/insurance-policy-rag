"""실습 3: 검색 데모 서버 (이 PC에서만 접속 가능).

실행:  .venv\\Scripts\\python.exe -I -X utf8 lab\\server.py
접속:  http://127.0.0.1:8000
"""
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock
from urllib.parse import parse_qs, urlparse

LAB = Path(__file__).resolve().parent
sys.path.insert(0, str(LAB))
import search  # noqa: E402

HOST, PORT = "127.0.0.1", 8000
SEARCH_LOCK = Lock()  # 모델 호출은 한 번에 하나씩


class Handler(BaseHTTPRequestHandler):
    def send(self, body, content_type="application/json", status=200):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        url = urlparse(self.path)
        params = parse_qs(url.query)
        if url.path in ("/", "/search_demo.html"):
            self.send((LAB / "search_demo.html").read_bytes(), "text/html")
        elif url.path == "/api/search":
            query = params.get("q", [""])[0].strip()
            raw_k = params.get("k", ["5"])[0]
            if not query or not raw_k.isdigit():
                self.send({"error": "q와 k(숫자)가 필요합니다."}, status=400)
                return
            with SEARCH_LOCK:
                self.send(search.vector_search(query, int(raw_k)))
        elif url.path == "/api/chunks":
            lines = search.CHUNKS.read_text(encoding="utf-8").splitlines()
            self.send([json.loads(line) for line in lines])
        elif url.path == "/api/questions":
            self.send((LAB / "test_questions.json").read_bytes())
        else:
            self.send({"error": "없는 주소"}, status=404)


def main():
    search.vector_search("준비", 1)  # 첫 검색이 느리지 않게 모델을 미리 읽는다
    print(f"http://{HOST}:{PORT} (끝내기: Ctrl+C)", flush=True)
    ThreadingHTTPServer((HOST, PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
