# 파싱 출력 방식 조사 (2026-12-01)

방법: 웹 검색 후 핵심 자료는 원문을 받아 확인. 에이전트 미사용. 검색 범위에서의 결과이며 전수 조사가 아님.

## 결론 (Claude의 종합. 우리 약관에서는 미측정)
- 금융·보험 약관용으로 합의된 단일 파싱 표준은 찾지 못함. 한국어 보험약관 파서 벤치마크도 찾지 못함.
- 제안: 원문·쪽·좌표·제목 경로·요소 종류를 구조화 레코드로 보관하고, 청킹·색인·제출용 텍스트를 따로 만든다.
- 대회 비교 대상: (1) 글자층 + 좌표를 자체 레코드로 (2) DoclingDocument + 자체 청커(HybridChunker) (3) 마크다운 + 제목 기준 분할. 표 쪽은 별도 비교.

## 원문을 확인한 자료
- https://arxiv.org/abs/2604.12047 (ICSE-SEIP 2026): 영어 금융 보고서, 파서 6종, 쪽 단위 검색(SPLADE, 512토큰). 서술형 MRR pdfminer .646 / pdfplumber .634 / PyMuPDF .626, 표 pdfplumber .807 / pdfminer .793 / PyMuPDF .782. 마크다운 변환기 비교는 아님.
- https://arxiv.org/abs/2609.31660 (프리프린트): 인도 규정 4문서, pypdf 원문 / 원문+제목 태그 / Docling 마크다운 x 청킹 3 x 임베딩 5 + BM25. 파서x청커 상호작용 유의, 모든 조합 근거 보존 98% 초과. 영어, LLM 생성 질문.
- https://doi.org/10.3390/app16105069 (arXiv 2604.04948): 포르투갈어 행정문서 36개, 50문항, LLM 채점 답변 정확도. Docling 재귀 84.7, PDFLoader 재귀 86.2, Docling 계층 분할+경로 메타데이터 91.2, +이미지 설명 94.1. 표 문항(9개) 66.6 -> 99.8.
- https://arxiv.org/abs/2605.24973 (MinerU-Popo): LLM 답변 입력 형식. 전체 Markdown 65.5 / JSON 64.2, 위치 질문 41.7 / 61.6. 검색 비교 아님.
- https://arxiv.org/abs/2604.08538 (ParseBench): 보험·금융·정부 문서 약 2,000쪽, 14방식, 5개 항목 모두 강한 방식 없음. 상위인 LlamaParse의 회사(LlamaIndex) 벤치마크로 알려짐(검색 결과의 블로그 기준).
- https://github.com/docling-project/docling/blob/main/docs/concepts/chunking.md : 마크다운 후처리 방식과 DoclingDocument 자체 청커 방식을 모두 안내. 표 분할 시 머리행 반복이 기본값.
- https://learn.microsoft.com/en-us/azure/ai-services/document-intelligence/concept/retrieval-augmented-generation?view=doc-intel-4.0.0 : Layout 마크다운 출력으로 의미 단위 청킹 안내 (ms.date 2026-08-15).
