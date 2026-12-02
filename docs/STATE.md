# STATE: 지금 상태

**덮어쓰는 문서.** 현재 사실만 남기고 지난 내용은 `HISTORY.md`로 옮긴다. 40줄을 넘기지 않는다.

마지막 갱신: 2026-12-02 (발표 PDF(이미지 방식) docs/presentation_B.pdf, HTML도 있음. 발표자료 B(Electric Studio, BMA8BdSk…) 채택. 발표자료 14장(아티팩트 71rKWQsm…, 간소화 완료). 리더보드 최고 0.9800 = 재정렬 후보 20(API). Run 20 온프레미스 재정렬: 내려받기 완료, 1단계 불합격, 2단계 실행 중. 커밋 852c8bb 이후 변경 미커밋)

## 현재 단계
**수업 실습 틀을 기본으로 진행.** 실습 1~3 완료, 채점기 작성, 평가 문항 초안 30개 생성.
**사용자 검수 완료:** 30개 중 `s39`는 이후 사용자 지시로 제외, 29개 사용 (`eval/review_result.json`).
- 비공개 아티팩트: 구조도 https://claude.ai/artifact/FweKYqH9yDSGyRJSiyqBLm , 전처리 https://claude.ai/artifact/5e6xzVYrVvVvmepoHESEht / 저장소(비공개): https://github.com/CodeY0ung/insurance-policy-rag / 절차: `docs/HANDOFF.md`
- 현재 작업 폴더 `Desktop\dev\insurance_policy_rag`: 환경 구성 완료 (.venv, 약관 PDF, 검색 DB, `eval/review.html`)

## 다음 할 일
1. (진행 중) 웹 챗봇 chatbot/ 완성(서버 실행 중 8000). Run 20: 1단계 불합격(v4 0.870). 2단계 불합격(v4 0.896). 3단계 중단. Run 22 v4 0.8585 불합격. Run 23 v4 0.8750 불합격. Run 24 Haiku v4 0.920. Run 25 미채택. Run 26 온프레미스 순위 모델 학습: 질문 1,240개 생성, 후보 생성 완료(정답 포함 98.4%), 3단계 결과: v4 0.9070(nano 0.8609, 구간 0 포함) 불합격, 다음 선택은 사용자 결정(run_log). 청킹 상한 측정(Run 21): 차이 0, 청킹은 병목 아님, 2단계=local_stage2.py(Qwen3-Reranker-4B), 이후 local_stage3.py(Qwen3-4B-Instruct 순서 정하기). 합격 기준·기대는 run_log Run 20. 모두 `HF_HUB_OFFLINE=1 .venv-gpu\Scripts\python.exe -I -X utf8 eval\<파일>`.
2. 구조도 https://claude.ai/artifact/AYy9FmxZEnhNH8QywBcB8b , 변경 기록 https://claude.ai/artifact/XFB34KQAyMft6UPnyWBtgD (둘 다 0.9773 반영). 기준 구성: `RAG_DEVICE=cuda RAG_EMBED_DEVICE=cuda .venv-gpu\Scripts\python.exe contest\make_submission.py tree_kure40_arctic_llm <이름>`. 제출 파일은 한 번만 생성. 12-02 제출 1/20.
3. `eval/v3/image_confirm.json`·`eval/v2/final.json` 측정 금지. 취몽 hooks 설치됨(커밋에서 `.claude/settings.json` 변경·`.bak` 제외, 대회 질문을 프롬프트에 붙이지 않기).

## 진행 현황
| 항목 | 상태 |
|---|---|
| 하네스, 실습 1~3 | 완료 |
| 파서 조사·11종 맞대결, 파이프라인 조사, 파싱 방식 조사 | 완료 (검색 성능 측정 아님) |
| 자체 평가셋 | v2 개발용 236 / 최종용 120, v3 그림 기반 조정용 84 / 확인용 43(미측정), v4 대회 말투 86(전부 조정용), 모두 모델 검수. 보조: 사용자 검수 29, 고객 14 |
| 대회 코드 | 색인·하이브리드·리랭킹·답변 구현 (제출 파일 생성은 아직) |
| 실습 4~7, 어려운 평가셋 | `lab/`에 완성 (어려운 평가셋 아티팩트 게시 전) |
| Baseline 제출 | 파일 생성·형식 검사 완료, 재현 문제 수정 중, 업로드 전 |

## 점수
- **채택(Run 6, 개발용 236): 하이브리드+리랭킹 MRR@5 0.8152 / Hit@1 0.78 / Hit@5 0.88**
- 벡터만(Run 3A): MRR@5 0.6769 / Hit@1 0.58 / Hit@5 0.83** (95% 구간 0.63~0.73). 정제 0.6734 -> 판단 불가
- 보조(Run 1, 29문항): MRR@5 0.5989 / Hit@1 0.48 / Hit@5 0.76. 95% 구간 약 0.45~0.75
- 고객 14 (Run 1C): MRR@5 0.2690 / Hit@5 0.71. Run 2 정제: 29문항 0.6063, 14문항 0.2345 -> 판단 불가
- **리더보드 최고: 재정렬 후보 20 MRR@5 0.9800 / Hit@1 0.968 / Hit@5 0.992** / 후보 10 0.9773 / arctic-ko 교체 0.9436 / arctic 추가 0.9408 / G + KURE 0.9175 / 문서 트리 G 0.8295 / 0.760 / 0.928 / 튜닝 MRR@5 0.7707 / Hit@1 0.716 / Hit@5 0.856 (Baseline 0.5321 = 배포값과 동일). 대회 질문으로 평가셋을 만들지 않고, Claude는 Run 2 뒤 대회 질문을 한 번 읽음(경향만). 질문을 평가셋·코드·문서에 옮기지 않고 정답을 찾지 않는다

## 확인이 필요한 것
- `eval/parser_eval/PROTOCOL.md`의 "채점 구현 비공개" 문구는 평가를 재개할 때 고친다. 클라우드 파서, GPU 노트북, API 임베딩, LLM 질의 재작성(외부 전송)은 사용자 허락 필요.
- 평가셋 확대 전: 표본 방식(쪽당 1구간으로는 300문항 불가), LLM 캐시 덮어쓰기, 중복 제거 규칙, 개발용/최종용 분리 기준.
- 외부 공유 금지 규칙: Anthropic 서버 전송은 상관없다고 사용자가 전달(출처 원문 미확인). 사용자는 말투 참고가 가능하다고 봄(명시적 허용은 미확인). SPEC 안전 규칙에 반영함.
- 검수 30문항의 느슨한 정답 위치(s19, s21, s29 등) 확인 필요.
- PyMuPDF 라이선스(AGPL-3.0): 코드 제출 조건 확인. `ANTHROPIC_API_KEY` 없으면 헤드리스 모드.
