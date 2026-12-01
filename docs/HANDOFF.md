# 다른 PC에서 이어 작업하기

작성: 2026-12-01. 현재 상태는 `STATE.md`, 지난 결정과 이유는 `HISTORY.md`.

저장소(비공개): https://github.com/CodeY0ung/insurance-policy-rag
```
git clone https://github.com/CodeY0ung/insurance-policy-rag.git
```
2026-12-01에 이 PC의 빈 폴더에 새로 받아 4절의 환경 생성, 해시 확인(PDF는 기존 파일 복사), 테스트, 청킹, 검수 화면, DB 생성이
성공함을 확인했다(패키지·모델은 캐시 사용). 실제 다른 PC에서는 확인하지 않았다. 재생성한 `chunks.jsonl`, `review_set.json`은
내용이 같고 줄바꿈(CRLF) 때문에 변경으로 보일 수 있다.

## 1. 지금까지의 주요 내용
| 구분 | 한 일 | 결과·위치 |
|---|---|---|
| 하네스 | SPEC/STATE/HISTORY, 훅 2개, 스킬 2개 | `CLAUDE.md`, `.claude/` |
| 실습 1 | 파서 3종 비교 | `lab/pdf_parser_compare.py` |
| 파서 조사 | 64개 조사, 로컬 11종 맞대결, PyMuPDF는 **임시** 후보 | `docs/research/parser_research.md`, `lab/parsers/` |
| 파서 전수 평가 | 기준 문서만 작성하고 중단 | `eval/parser_eval/PROTOCOL.md` |
| 파이프라인 조사 | 후보 A~E. 우리 약관에서 성능은 미측정 | `docs/research/pipeline_research.md` |
| 파싱 방식 조사 | 단일 표준은 찾지 못함. 구조화 레코드 방식 제안(미측정) | `docs/research/parsing_methods_2026-12.md` |
| 대회 규칙 | 사이트 안내와 수업 PDF로 확인, Claude의 오류를 정정 | `docs/SPEC.md` |
| 실습 2 | 청킹 3종 비교, `chunks.jsonl` 66개(36~45쪽) | `lab/lab2_parse.py`, `lab/lab2_chunk.py` |
| 실습 3 | e5-small + Chroma 검색 데모 | `lab/build_db.py`, `search.py`, `server.py` |
| 채점기 | 대회 안내 절차의 근사 구현, 테스트 10개 | `eval/scorer.py` |
| 평가 문항 | Sonnet 생성 → 코드 검사 → Opus 검사 → 초안 30개 | `eval/build_eval.py`, `review_set.json` |

**결정:** 뼈대는 수업 지시대로, 대회 규칙·성능에 필요한 변경은 `contest/`에서 측정하며 적용한다.

**아직 없는 것:** 우리 시스템의 검색 점수, 대회용 코드, 리더보드 제출.

**공개 화면(비공개 아티팩트):** 대회 규칙과 진행 설명 https://claude.ai/artifact/XZkDjq6fRnVbj8WCdcX7Rw ·
파이프라인 조사 https://claude.ai/artifact/1sUuQxNUfQNAriprL9fvnM

## 2. 이 PC를 떠나기 전에 (검수 결과)
검수 선택은 **이 PC의 브라우저에만** 저장돼 git으로 옮겨지지 않는다. 검수한 것이 있으면:
1. 검수 화면에서 "검수 결과 저장"을 누른다.
2. 받은 `review_result.json`을 새 PC로 옮기거나, `eval/review_result.json`으로 복사해 커밋한다.
3. 새 PC의 검수 화면에서 "저장한 결과 불러오기"로 연다.

화면을 최신 코드로 다시 만들어도 같은 브라우저의 선택은 남는다. 불러오기 버튼이 보이지 않으면 새로고침한다.

## 3. 새 PC에 필요한 것
- Git, GitHub 로그인(비공개 저장소)
- [uv](https://docs.astral.sh/uv/) (Python 3.11 가상환경 생성용)
- PATH의 `python` 명령: `.claude/settings.json`의 훅이 `python`으로 실행된다
- Claude Code 로그인: 평가셋 생성과 실습 6~7의 헤드리스 호출에 사용 (`ANTHROPIC_API_KEY`가 있으면 API도 가능)
- Chrome (검수·비교 화면)
- 선택: 수업 PDF·프롬프트 docx (저장소에 없음. 요약은 `lab_requirements.md`)
- 선택: `lab/parsers/`의 11종 비교를 다시 돌리려면 Java 21과 Node (kordoc, OpenDataLoader)

## 4. 환경 만들기 (PowerShell, 저장소 폴더에서)
```
uv venv --python 3.11 --seed .venv
uv pip install --python .venv/Scripts/python.exe -r lab/requirements.txt
.venv\Scripts\python.exe -I -X utf8 scripts\fetch_policy.py
.venv\Scripts\python.exe -I -X utf8 eval\test_scorer.py
.venv\Scripts\python.exe -I -X utf8 lab\build_db.py
```
- `build_db.py`는 처음에 임베딩 모델(약 0.47GB, 리비전 고정)을 내려받는다.
- `lab/requirements.txt`는 Windows에서 고정한 목록이다. 다른 OS에서의 설치는 확인하지 않았다
  (가상환경의 Python 경로도 `.venv/bin/python`으로 바뀐다).
- 파서 전수 평가용 추가 환경(`.venvs/`)은 올리지 않았다. 설치 확인도 끝나지 않았던 상태다.

## 5. 올리지 않은 화면 다시 만들기
| 파일 | 명령 (`.venv\Scripts\python.exe -I -X utf8` 뒤) |
|---|---|
| `eval/review.html` (검수 화면) | `eval\make_review.py` |
| `lab/chunk_compare.html`, `chunks.jsonl` | `lab\lab2_chunk.py` |
| `lab/pdf_parser_compare.html` | `lab\pdf_parser_compare.py` (파서 실행, 몇 분) |
| `lab/parser_showdown.html` | `lab\parsers\build_report.py` (`results.json` 사용) |

`eval/make_review.py`는 `review_set.json`도 다시 쓴다. 검수 결과를 `review_set.json`에 직접 적지 말고
`review_result.json`으로 따로 둔다.

`eval/build_eval.py`는 `eval/raw/`의 저장된 LLM 응답을 쓴다. 입력 글이 달라지면 다시 호출하며, 그때는 결과가 달라질 수 있다.

## 6. 새 세션에서 첫 요청 예시
> STATE.md와 HANDOFF.md를 읽고, 환경이 만들어졌는지 확인한 뒤 평가 문항 검수를 이어가자.

## 7. 저장소 주의
- **비공개로 유지한다.** 약관에서 뽑은 글(청크, 평가 문항, 파서 출력, LLM 입력 기록)이 들어 있다.
- 대회 질문 파일(`submission_template.json` 등), `.env`, 원본 PDF는 커밋하지 않는다.
- Docker는 쓰지 않았다. 필요한 것은 Python 패키지와 모델이며, Claude Code·훅·Chrome은 호스트에서 쓴다.
