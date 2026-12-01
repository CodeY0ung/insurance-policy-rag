# RAG 파이프라인 조사 요약 (2026-11-30)

- 방법: 워크플로 `rag-pipeline-research`, 에이전트 9명(검색 6, 검증 2, 구성 1). 주장 165건 수집, 42건 재확인(확인 28, 부분 확인 14, 반박 0).
- 원본: `pipeline_research_raw.json` (주장, 검증, 선택지, 빈틈, 후보 파이프라인, 평가 제안)
- 보고서: https://claude.ai/artifact/1sUuQxNUfQNAriprL9fvnM (원본 `pipeline_report.template.html` → `build_pipeline_report.py`)

## 후보
- A 빠른 기준선: 500자 창 + e5-small + Kiwi BM25, 리랭커 없음
- B 균형형(조사안과 Claude 추천): 제n조 청킹 + snowflake-arctic-embed-l-v2.0-ko + Kiwi BM25 + KURE-Reranker-nano
- C 로컬 최고 품질형: KURE-v3 + 학습형 sparse + 큰 리랭커
- D KURE-v2 토큰 매칭 + 글자 2-gram
- E 무료 GPU 상한형 (약관·대회 질문 외부 전송, 허락 필요)

## Claude가 덧붙인 판단
- B의 첫 실행에서는 경로 머리말, 특약명 가산, 유사 조항 묶기, 원문 구간 확장, 표 전용 처리를 끄고 하나씩 켠다.
- 정정: "질문 문장에 따라 분기" 금지는 수업 자료에 없는 문구였다(Claude가 SPEC의 대회 규칙 칸에 넣음). 특약명 감지를 금지하는 문구는 수업 자료에서 찾지 못함. 이후 대회 사이트 안내 내용을 확인: 금지 항목 없음. 채점 절차(NFKC, 공백·문장부호 제거, 2-gram, 중복 반영 coverage 0.7)는 공개돼 있음.
- 파이프라인 비교의 유의성은 대응 t-검정 또는 순열 검정. (파서 평가 PROTOCOL의 부트스트랩 구간은 아직 바꾸지 않음.)

## 직접 재확인한 것
- LawIRKo MRR@5 6개 모델 값: 공식 결과 파일과 일치.
- 주요 모델 8개의 존재·라이선스·가중치 크기: Hugging Face API. e5-small은 MIT, 나머지 Apache-2.0.

## 한계
- 이 약관에서 잰 검색 점수 없음. CPU 시간·메모리 미측정, 추천 모델 미설치.
- 한국 보험 약관의 직접 근거는 소규모 개인 저장소(24~60문항)뿐.
