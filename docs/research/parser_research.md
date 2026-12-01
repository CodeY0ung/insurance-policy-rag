# PDF 파서 조사 보고서 (2026-11-30)

Sonnet 조사 6 + 검증 2, Opus 총괄 2. 원자료는 `parser_research_raw.json`. **우리 PDF에서의 맞대결 결과가 아니라, 시험 순서를 정하기 위한 자료다.**

수집 주장 236건, 우선순위 근거 기준을 통과한 주장 169건 (원문을 연 공식 문서·저장소, 논문, 독립 벤치마크, 재현 가능한 기업 기술 블로그).

## 점수 규칙
- 프로젝트 적합도 가중치: {"korean_text_fidelity": 25, "table_structure": 20, "source_text_preservation": 15, "local_cpu_feasibility": 15, "structure_metadata": 10, "speed": 5, "license_cost": 5, "maintenance": 5}. 근거 없는 항목은 2/5.
- 우선순위 = 적합도 × (0.6 + 0.4 × 근거 신뢰도/100). 신뢰도 = 통과 자료 중 주소별 상위 3개 평균.
- 출처 기본점: {"fact": {"peer_reviewed": 75, "preprint": 60, "independent_benchmark": 65, "official_docs": 90, "official_repo": 90, "vendor_marketing": 55, "company_eng_blog": 55, "personal_blog": 40, "community": 35, "listicle": 15}, "performance": {"peer_reviewed": 85, "preprint": 70, "independent_benchmark": 80, "official_docs": 45, "official_repo": 45, "vendor_marketing": 25, "company_eng_blog": 55, "personal_blog": 45, "community": 30, "listicle": 10}}
- **한계:** 적합도 세부 점수는 Opus의 판단이다. 상위 후보의 신뢰도는 대부분 80~97로 비슷해 순위는 사실상 적합도 판단이 좌우한다. 1~2점 차이는 의미가 없다. 근거 신뢰도는 자료의 강도이지 우리 문서에 맞는 정도가 아니다(상위 근거 다수가 영어 문서).

## 우리 PDF 직접 확인 (조사 후 추가)
- pymupdf 추출 230,288자 중 공백 46,910개(20.4%). 합성 공백을 끄면(TEXT_INHIBIT_SPACES) 229,838자 중 46,460개(20.2%). **실제 공백 글자가 있다.**
  - 조사에서 제기된 MuPDF 한글 합성 공백 버그와 pdfplumber x_tolerance 위험은 이 PDF에서 영향이 작을 것으로 본다. pdfplumber로는 아직 실행하지 않았다.
- 겹쳐찍기 글자(같은 글자, 가로·세로 1pt 미만): 82쪽의 9개뿐. 다른 정의로는 더 나올 수 있다.

## 우선순위 (신뢰 출처로 재계산)
| 순위 | 파서 | 우선순위 | 적합도 | 근거 신뢰도 | 역할 |
|---|---|---|---|---|---|
| 1 | pdfplumber | 74.0 | 76 | 93 | 주 파서 후보 1순위 (본문과 선 있는 표 동시 처리, PyMuPDF와 맞대결 필요) |
| 2 | PyMuPDF (get_text / find_tables) | 73.5 | 75.5 | 93 | 주 파서 후보 1순위 (본문 텍스트 추출, pdfplumber와 맞대결 필요) |
| 3 | OpenDataLoader PDF (한컴) | 67.2 | 70 | 90 | 구조 메타데이터 보조·주 파서 후보 (keep_line_breaks=True, 로컬 모드) |
| 4 | kordoc | 64.4 | 70 | 80 | 한국어 특화 주 파서 후보 (원문 보존 검사 통과 시에만 채택) |
| 5 | Docling | 63.8 | 66.5 | 90 | 표 구조 보조 후보 (본문 원문 추출용으로는 비추천, 이미 10쪽 시험함) |
| 6 | pypdfium2 | 63.8 | 65.5 | 93 | 교차 검증용 보조 (빠른 원문 대조, 표 기능 없음) |
| 7 | pymupdf4llm / PyMuPDF Layout (to_markdown) | 62.4 | 65.5 | 88 | 참고·구조 보조 (이미 10쪽 시험함, 본문은 core get_text가 더 안전) |
| 8 | pdfminer.six | 62.3 | 64 | 93 | 교차 검증용 보조 (pdfplumber의 하부 엔진, 단독 표 기능 없음) |
| 9 | Camelot | 57.7 | 60.5 | 88 | 표 전용 보조 (선 있는 부표의 셀 구조 확인용) |
| 10 | pypdf | 55.0 | 56.5 | 93 | 참고만 (최신판 한글 줄바꿈 이상 보고로 후순위) |
| 11 | MinerU | 54.7 | 57 | 90 | 참고만 (flash/txt 모드도 원문 변형 위험이 커 후순위) |
| 12 | Upstage Document Parse | 53.3 | 54 | 97 | 참고만 (외부 업로드라 사용자 허가 필요, 로컬 후보가 실패할 때의 대안) |
| 13 | Poppler pdftotext | 40.7 | 56.5 | 30 | 한글 공백 교차 검증용 참고 (MuPDF 공백 문제 진단용) |

### 1. pdfplumber
- **강점:** 동료 심사 금융 RAG 논문에서 검색 성능 종합 1위였고 표 질문 MRR 0.807로 가장 높았다. AutoRAG 한글 실험에서 법률·공공 문서 공동 1위였다. 글자 단위 좌표, 글꼴, 크기를 모두 노출해 머리말·꼬리말 영역 잘라내기(page.filter, outside_bbox)와 겹쳐찍기 제거(dedupe_chars)를 직접 제어할 수 있다. find_tables가 셀 bbox를 주므로 병합 셀 범위를 계산할 수 있다. MIT 라이선스.
- **위험:** py-pdf 벤치 74%의 주원인이 단어 사이 공백 소실로 확인됐다(영어 논문 3건 직접 대조). 기본 x_tolerance=3은 공백 글자가 없는 PDF에서 공백을 지울 수 있다. 병합 셀은 None으로 나오고 공식 복원 API가 없어 bbox 비교 우회법이 필요하다. 과학 논문 표 TEDS는 낮다(0.22). 쪽당 약 0.16초로 텍스트 전용 라이브러리 중 느린 편이다.
- **우리 PDF에서 시험할 것:** (1) extract_text 기본값과 x_tolerance=1.5, x_tolerance_ratio 설정의 공백 비율을 비교한다. (2) dedupe_chars(tolerance=1) 전후의 겹쳐찍기 중복 수를 센다. (3) 부표 쪽에서 lines 전략 find_tables의 셀 bbox로 병합 범위가 복원되는지 본다. (4) 상하단 좌표로 머리말·꼬리말을 잘랐을 때 제n조 첫 줄이 남는지 확인한다. (5) 294쪽 전체 처리 시간을 잰다.
- **라이선스:** MIT
- **실행:** 예. 순수 Python(pdfminer.six 기반), CPU만 사용
- **근거:**
  - [100] peer_reviewed · 2026-04 · https://arxiv.org/pdf/2604.12047
  - [90] independent_benchmark · 2026-11 · https://github.com/py-pdf/benchmarks
  - [90] official_docs · 이해관계 · 2026-11 · https://pypi.org/project/pdfplumber/

### 2. PyMuPDF (get_text / find_tables)
- **강점:** 영어 텍스트 정확도 벤치마크(DocLayNet Law, py-pdf 96%)에서 최상위권이고 쪽당 0.004초로 매우 빠르다. get_text('text')는 레이아웃 분석을 거치지 않고 텍스트층을 그대로 읽는다(검증: 레이아웃 기본값 논란 기각). find_tables에 refine=True를 주면 병합 셀의 colspan/rowspan을 복원한다(1.28.2부터, 검증으로 '방법 없음' 기각). 2.2가 2026-11-25에 나와 표 버그 수정이 활발하다. 겹쳐찍기 중복 글자는 기본 동작과 TEXT_COLLECT_STYLES 플래그로 일부 걸러진다.
- **위험:** MuPDF may_add_space()가 한글 음절 뒤에 합성 공백을 넣지 않는 문제는 업스트림에서 아직 고쳐지지 않았다(2026-11-30 master 소스 확인). PDF에 공백 글자가 없고 위치로만 띄운 경우 단어 사이 공백이 사라진다. AutoRAG 한글 실험에서는 줄바꿈이 가끔 깨져 중하위였다(2024년판). 규칙 기반 표 검출은 법률 문서에서 약하다(Law F1 0.345). AGPL이라 코드를 배포할 때 조건을 따로 확인해야 한다.
- **우리 PDF에서 시험할 것:** (1) 공백 글자(U+0020)가 텍스트층에 실제로 있는지 rawdict로 센다. 공백 비율이 0.3 안팎이면 may_add_space 위험은 낮다. (2) 공백 비율과 '질 질병 병' 같은 겹쳐찍기 중복 수를 기본 플래그와 TEXT_COLLECT_STYLES 켠 경우로 비교한다. (3) 부표 쪽에서 find_tables(refine=True)의 to_html()과 기본 extract()를 비교한다. (4) 같은 쪽을 Poppler와 pdfplumber 결과와 글자 bigram으로 대조한다.
- **라이선스:** AGPL-3.0 또는 Artifex 상용 이중 라이선스
- **실행:** 예. Windows 휠, CPU만 사용, 추가 설치 없음
- **근거:**
  - [100] peer_reviewed · 2026-04 · https://arxiv.org/pdf/2604.12047
  - [90] independent_benchmark · 2026-11 · https://github.com/py-pdf/benchmarks
  - [90] official_docs · 이해관계 · 2026-11 · https://pypi.org/project/PyMuPDF/

### 3. OpenDataLoader PDF (한컴)
- **강점:** Java 11+만 있으면 GPU 없이 텍스트층을 읽고 JSON에 bbox, 제목, 읽기 순서(XY-Cut++)를 담아 준다. 조항 단위 청킹용 메타데이터에 유리하다. 로컬 모드는 자체 측정 쪽당 0.015초(Apple M4)다. Apache-2.0이고 2.5.24(2026-11-23)까지 활발히 관리된다. 한글 CID 오추출(#166)은 veraPDF 업그레이드로 닫혔다.
- **위험:** keep_line_breaks=False(기본값)이면 CJK 구분 없이 줄 끝에 공백을 붙이고, 줄 끝 하이픈과 em dash를 삭제한다(소스 확인, #767 open). 머리말·꼬리말 제거가 기본값이며 인접 쪽의 비슷한 위치 요소를 지운다. 과거에 본문 주석을 흡수한 사례(#385)가 있다. 연속 쪽 상단의 번호 붙은 조 제목을 지울 위험은 코드에서 추론한 것이다. 로컬 모드 표 점수는 자체 벤치 0.489, ParseBench 35.18로 낮다. 병합 셀 처리는 기업판에만 있다. 흰 글씨 숨은 텍스트 필터는 기본으로 꺼져 있다.
- **우리 PDF에서 시험할 것:** keep_line_breaks=True와 include_header_footer=True/False 두 경우로 실행해 제n조 제목과 각 쪽 첫 줄이 남는지 확인한다. 줄 끝 '-'와 '—'가 살아 있는지, 부표 병합 셀에서 값이 반복되는지 본다. convert()는 한 번에 전체 파일로 호출하고 294쪽의 시간과 메모리를 잰다.
- **라이선스:** Apache-2.0 (2.0 이전은 MPL 2.0)
- **실행:** 예. Java 21이 있고 GPU가 필요 없다(hybrid 모드는 별도 서버)
- **근거:**
  - [90] official_docs · 이해관계 · 2026 · https://opendataloader.org/llms-full.txt
  - [90] official_docs · 이해관계 · 2026-11 · https://pypi.org/project/opendataloader-pdf/
  - [90] official_repo · 이해관계 · 2026 · https://github.com/opendataloader-project/opendataloader-pdf

### 4. kordoc
- **강점:** 한국 공공문서를 겨냥해 만든 파서다. 표의 rowspan/colspan 읽기, 쪽을 넘는 표 병합, 머리말·꼬리말 제거(상하 12% 영역, 3쪽 이상 반복 기준)를 갖췄다. 저자 측정으로 글자 재현 99.887%, 표 구조 일치 98.24%다. MIT이며 Windows와 CPU에서 동작하고 공식 Python SDK가 있다. 2026-11-29에도 릴리스가 나올 만큼 활발하다.
- **위험:** 모든 수치가 저자 자체 측정이다. 정답 기준인 HWPX를 kordoc 자신이 파싱하고, opendataloader-bench 문서는 회귀 게이트로 쓰여 블라인드가 아니다(독립 재현 없음). 본문 줄꺾임을 조사·어미 휴리스틱으로 붙이거나 띄우는 후처리가 있고 끄는 옵션을 찾지 못했다. 소스 주석상 공백이 원문과 달라질 수 있다. OCR 모델이 캐시돼 있으면 자동 OCR이 돌 수 있어 ocr:false를 명시해야 한다. 글자 삭제(#122), 가짜 표(#119), 병합 셀 누락(#114) 같은 버그 이력이 짧은 간격으로 이어졌다. Node 20 설치가 추가로 필요하다.
- **우리 PDF에서 시험할 것:** ocr:false로 실행하고, 같은 쪽의 PyMuPDF·pdfplumber 원문과 공백을 뺀 글자열을 비교해 글자가 추가·삭제·재배열되지 않는지 본다. 줄 합치기로 생긴 공백 차이가 2-gram 판정에 주는 영향을 측정한다. 부표의 병합 셀 출력과 머리말 제거 후 조항 첫 줄 보존을 확인한다.
- **라이선스:** MIT (THIRD_PARTY 고지 별도)
- **실행:** 조건부 예. Node.js 20 이상과 npm 엔진을 설치해야 한다(이 조사에서는 설치하지 않음)
- **근거:**
  - [90] official_repo · 이해관계 · 2026-11 · https://github.com/chrisryugj/kordoc
  - [90] official_repo · 2026-10 · https://github.com/chrisryugj/kordoc/issues/122
  - [60] official_repo · 2026-10 · https://github.com/chrisryugj/kordoc/issues/119

### 5. Docling
- **강점:** 로컬 오픈소스 중 표 구조 점수가 가장 높다(독립 벤치 PubTables TEDS 0.86, opendataloader-bench 표 0.887). 제목 계층 등 문서 구조 정보가 풍부하다. MIT이고 2.154.0(2026-11-26)까지 매우 활발하다. CPU에서 OCR을 끈 실행이 가능하다(M3 기준 쪽당 약 0.32초, 피크 RAM 0.7~0.8GB).
- **위험:** 2.154.0 sanitize_text가 한글 줄 사이에도 공백을 붙여, 단어 중간 줄바꿈에 거짓 공백이 생긴다(휠 소스 확인). 대시·따옴표·'•' 정규화 일부는 끌 수 없다. Markdown 내보내기는 병합 셀을 열마다 반복한다(우회 PR 미병합). 병합 셀이 섞인 표에서 값이 흩어지거나 중복되는 이슈가 열려 있다. ParseBench 내용 충실도 66.9로 PyMuPDF4LLM보다 낮다. 4코어 x86에서 OCR을 끈 속도 측정이 없고, OCR과 표 모델을 켠 x86 측정은 쪽당 3.1초다.
- **우리 PDF에서 시험할 것:** do_ocr=False, do_char_normalization=False로 부표 쪽만 돌려 HTML(span 보존) 출력의 셀 구조를 PyMuPDF·pdfplumber 표와 비교한다. 본문은 원문 대비 거짓 공백 수를 센다. 294쪽 시간과 메모리를 이 노트북에서 잰다.
- **라이선스:** MIT
- **실행:** 예. Windows x86_64, CPU 가능(레이아웃·표 모델 다운로드 필요)
- **근거:**
  - [90] official_docs · 이해관계 · 2026-11 · https://pypi.org/project/docling/
  - [90] official_repo · 2026-11 · https://github.com/docling-project/docling-parse/issues/483
  - [90] official_repo · 2026-10 · https://github.com/docling-project/docling/pull/4810

### 6. pypdfium2
- **강점:** py-pdf 97%, DocLayNet Law 텍스트 F1 0.9839로 영어 텍스트 정확도 최상위다. AutoRAG 한글 실험에서 법률·공공 문서 공동 1위였다. 쪽당 0.003초로 가장 빠르다. 퍼미시브 라이선스이고 Windows 휠이 있다.
- **위험:** 표 추출 기능이 없다. 금융 RAG 표 질문에서는 6개 중 5위였다. 한글 규정 PDF에서 접힌 줄 끝 공백을 버린다는 보고가 있다(작성자 보고, 미재현). 글리프를 개별 객체로 그린 PDF에서는 단어 공백이 빠지고 가짜 줄바꿈이 들어간다(영어 사례). Docling 팀은 멀리 떨어진 토큰을 합치는 문제로 기본 백엔드에서 제외했다(수치 없음). AutoRAG 상거래 문서에서는 심하게 깨졌다.
- **우리 PDF에서 시험할 것:** 전체 294쪽을 몇 초 안에 뽑아 PyMuPDF·pdfplumber 결과와 공백 제외 글자열을 쪽별로 비교한다. 줄 끝 공백 손실 여부와 공백 비율을 확인한다.
- **라이선스:** Apache-2.0 또는 BSD-3-Clause (PDFium 의존성 라이선스 동봉)
- **실행:** 예. Windows x64 휠, CPU
- **근거:**
  - [100] peer_reviewed · 2026-04 · https://arxiv.org/pdf/2604.12047
  - [90] independent_benchmark · 2026-11 · https://github.com/py-pdf/benchmarks
  - [90] official_docs · 이해관계 · 2026-11 · https://pypi.org/project/pypdfium2/

### 7. pymupdf4llm / PyMuPDF Layout (to_markdown)
- **강점:** ParseBench 로컬 오픈소스 가운데 내용 충실도(75.25)와 종합 점수가 가장 높았다(비한국어, 버전 미상). Markdown 제목, page_chunks, 머리말·꼬리말 분류를 제공한다. CPU에서 쪽당 약 0.09초다. 표 셀 리가처 누락(#5185)은 2.2에서 고쳐졌다.
- **위험:** use_ocr 기본값 True는 아이콘이나 QR이 있는 쪽에서 ONNX 판정에 따라 OCR을 실행할 수 있다. 이때 언어 기본값은 eng이며 원문에 없는 글자가 섞일 수 있다(2.2 소스 확인). header=False는 쪽 상단의 본문 줄을 머리말로 오분류해 지운 보고가 있다. 표 벤치에서 21개 중 18위, opendataloader-bench 표 0.401로 약하다. 2단 읽기 순서 이슈 #508이 열려 있다. AGPL.
- **우리 PDF에서 시험할 것:** use_ocr=False를 명시하고 header/footer를 켠 경우와 끈 경우를 비교해 각 쪽 첫 줄과 마지막 줄이 사라지지 않는지 본다. 앞서 10쪽 결과를 PyMuPDF get_text 원문과 글자 단위로 대조해 추가·누락 글자를 센다.
- **라이선스:** AGPL-3.0 또는 Artifex 상용 (Layout도 1.28.2부터 AGPL)
- **실행:** 예. pymupdf 2.2 휠에 포함, CPU
- **근거:**
  - [90] official_docs · 이해관계 · 2026 · https://pymupdf.readthedocs.io/en/latest/document.html#Document.to_markdown
  - [90] official_docs · 이해관계 · 2026-08 · https://pymupdf.io/blog/open-source-all-the-way-down-pymupdf4llm-goes-fully-agpl
  - [85] preprint · 2026-03 · https://arxiv.org/html/2603.18652

### 8. pdfminer.six
- **강점:** 금융 RAG 서술형 검색 1위(MRR 0.646)이고 청커가 바뀌어도 가장 안정적이었다. AutoRAG 한글 실험에서 의료·금융 1위였고 띄어쓰기를 잘 보존했다. CJK 지원을 명시한다. MIT.
- **위험:** word_margin 기준으로 언어와 무관하게 공백(LTAnno)을 삽입하므로 자간이 넓은 한글에 거짓 공백이 생길 수 있다(코드 추론). boxes_flow 때문에 읽기 순서가 보장되지 않는다. py-pdf 텍스트 품질은 90%로 중간이다. 마지막 릴리스가 2026-01-07이고 ToUnicode 관련 이슈 일부가 열려 있다. 표 추출 기능이 없다.
- **우리 PDF에서 시험할 것:** LAParams 기본값과 word_margin 조정값으로 뽑아 pdfplumber 결과와 공백 위치 차이를 비교한다. 부표 근처에서 읽기 순서가 바뀌는지 본다.
- **라이선스:** MIT
- **실행:** 예. 순수 Python, CPU
- **근거:**
  - [100] peer_reviewed · 2026-04 · https://arxiv.org/pdf/2604.12047
  - [90] independent_benchmark · 2026-11 · https://github.com/py-pdf/benchmarks
  - [90] official_docs · 이해관계 · 2026-01 · https://pypi.org/project/pdfminer.six/

### 9. Camelot
- **강점:** lattice 모드는 괘선 있는 표에 맞춰져 있다. 2.2.0부터 pdfium 백엔드가 기본이라 Ghostscript가 필요 없다. 기본 설정(copy_text=None)에서는 병합 셀 텍스트를 복제하지 않는다. 법률 문서 표 검출 정밀도는 0.887로 높다. 괘선이 글자 사이를 지나는 줄을 나누는 수정(PR #887)이 2026-11-27 master에 병합됐다. MIT.
- **위험:** 법률 문서 표 검출 재현율이 0.247로 낮다(0.11.0, flavor 미명시). 텍스트는 playa(pdfminer 호환)가 읽고, 한글 셀 검증 근거가 없다. shift_text 기본값이 병합 셀 글자를 왼쪽·위 칸으로 옮겨 선형화 순서가 원래 시각 위치와 달라질 수 있다. PR #887은 PyPI 2.2.0에 아직 없다.
- **우리 PDF에서 시험할 것:** 선 있는 부표 몇 쪽에 lattice를 돌려 표 검출 여부, 한글 셀 글자, 병합 셀 위치를 PyMuPDF find_tables(refine=True)와 pdfplumber 결과와 비교한다. 본문 쪽에서 표 오검출이 생기는지도 본다.
- **라이선스:** MIT
- **실행:** 예. Python 3.11 이상, CPU, pdfium 기본 백엔드(ml flavor는 PyTorch 필요라 제외)
- **근거:**
  - [90] official_docs · 이해관계 · 2026-11 · https://pypi.org/project/camelot-py/
  - [90] official_docs · 이해관계 · 2026 · https://camelot-py.readthedocs.io/en/stable/user/advanced.html
  - [85] preprint · 2026 · https://arxiv.org/html/2511.16134v2

### 10. pypdf
- **강점:** 순수 Python이고 BSD-3이며 7.2.0(2026-11-26)까지 활발하다. py-pdf 벤치 97%, 영어 규제 문서 RAG에서 섹션 청킹과 조합해 Recall@10 최고(0.958)였다. pypdfium2의 줄 끝 공백 손실을 pypdf 공백으로 보정한 한글 사례가 있다.
- **위험:** 한글 PDF 4,661쪽에서 단어 중간 줄바꿈이 6.14의 622곳에서 6.20의 18,353곳으로 늘었다는 보고가 있고, 같은 행렬 규칙이 7.2.0에도 남아 있다(원인은 추정, 7.x 미재현). 7.1.0부터 단어 안 공백 삽입 이슈 #4502가 열려 있다. 구 PyPDF2는 한글 실험과 금융 RAG에서 최하위였다. 표 추출이 없다.
- **우리 PDF에서 시험할 것:** 7.2.0으로 몇 쪽을 뽑아 한글 단어 중간 줄바꿈과 단어 안 공백 수를 PyMuPDF 결과와 비교한다. 이상이 많으면 버전을 고정하거나 제외한다.
- **라이선스:** BSD-3-Clause
- **실행:** 예. 순수 Python 휠
- **근거:**
  - [100] peer_reviewed · 2026-04 · https://arxiv.org/pdf/2604.12047
  - [90] independent_benchmark · 2026-11 · https://github.com/py-pdf/benchmarks
  - [90] official_docs · 이해관계 · 2026-11 · https://pypi.org/project/pypdf/

### 11. MinerU
- **강점:** 4.x의 '--tier flash --ocr-mode txt'는 추론 모델 없이 텍스트층을 읽는다. KoOCR-Bench(한국어 실문서 604쪽)에서 mineru-4 (advanced)가 3위(0.7523)였다. 레이아웃 라벨과 제목 등 구조 정보가 풍부하다. CPU 실행을 공식 지원한다.
- **위험:** MDPBench 한국어에서 MinerU 2.5 파이프라인 6.8점으로 최하위권이었다(검증 수치, 단 2.5 버전과 이미지 벤치). flash 모드도 DocVortex가 줄과 블록을 재구성하고 공백류를 변환한다. 기본 Markdown은 HEADER, FOOTER, PAGE_NUMBER, ASIDE_TEXT를 빼므로 조항이 aside로 오분류되면 사라진다. txt 쪽에서 대비가 낮은 줄을 로그 없이 지우는 #5800이 열려 있다. Windows 설치·CLI 변경 이력이 있다. 라이선스에 추가 조건이 있다.
- **우리 PDF에서 시험할 것:** 쓴다면 mineru-kit parse --tier flash --ocr-mode txt로 몇 쪽만 돌려, 원문 대비 글자 추가·누락과 aside·header로 빠진 조항이 있는지 확인한다. 통과하지 못하면 후보에서 뺀다.
- **라이선스:** MinerU Open Source License (Apache-2.0 + MAU 1억·월매출 2천만 달러 초과 시 상용 허가, 온라인 서비스 표기 의무)
- **실행:** 조건부 예. CPU 가능, flash는 모델 불필요. 설치는 확인하지 않음
- **근거:**
  - [90] official_repo · 이해관계 · 2026-11 · https://github.com/opendatalab/MinerU
  - [90] official_repo · 2026 · https://github.com/opendatalab/MinerU/blob/master/LICENSE.md
  - [90] official_docs · 이해관계 · 2026 · https://opendatalab.github.io/MinerU/quick_start/

### 12. Upstage Document Parse
- **강점:** 한국어 입출력을 공식 지원하고 표를 HTML로 준다. AutoRAG 한국어 정성 비교에서 RAG에 가장 쓰기 편했다(2024년판). 294쪽 비용은 Standard 약 1.47~2.94달러(VAT 별도)로 낮다. ocr=auto에서는 디지털 PDF의 텍스트층 사용이 시사된다.
- **위험:** 출력이 텍스트층과 글자 단위로 같다는 보장이 없다. enhanced와 auto의 복잡한 쪽은 VLM이 생성한다. 한국어 계약서 벤치(CER 0.178)는 이미지 OCR 평가라 디지털 PDF 근거가 못 되지만, Markdown 변환이 병합 셀 내용을 중복 삽입한 사례가 있다. 외부 업로드가 필요하고 무료 서비스 데이터는 학습에 쓰일 수 있는 예외가 약관에 있다. 결과 재현성이 API 버전에 묶인다. 자사 DP-Bench 수치는 판매사 측정이다.
- **우리 PDF에서 시험할 것:** 사용자가 약관 PDF 업로드를 허가한 경우에만, Standard·ocr=auto로 몇 쪽을 보내 출력 글자를 텍스트층과 대조하고 병합 셀 중복 여부를 본다. 대회 질문은 보내지 않는다.
- **라이선스:** 상용 API (Upstage 이용약관)
- **실행:** 아니오(클라우드 API). 업로드와 API 키 필요
- **근거:**
  - [100] independent_benchmark · 2026-08 · https://github.com/ydking0911/OCR-Benchmark
  - [100] independent_benchmark · 2026-08 · https://github.com/ydking0911/OCR-Benchmark/blob/master/README.md
  - [90] official_docs · 이해관계 · 2026-11 · https://www.upstage.ai/pricing/api

### 13. Poppler pdftotext
- **강점:** MuPDF가 한글 단어 공백을 잃은 PDF에서 Poppler pdftotext는 공백을 유지했다는 신고자 비교가 있다(이슈 원문 확인). 최신 26.11.0(2026-11-05)이고 Windows는 conda-forge 패키지로 받을 수 있다. 영어 py-pdf 벤치는 92%다.
- **위험:** 한글 비교 근거는 신고자 1명의 PowerPoint·합성 PDF 사례뿐이고 Poppler 버전과 옵션도 적혀 있지 않다. 표 추출이 없다. -layout은 위치를 맞추려 공백을 넣고, -raw는 더는 권장하지 않는다. 이 PC의 Git Bash에 있는 pdftotext는 Poppler가 아니라 Xpdf 4.00이라 혼동하면 비교가 무효가 된다. GPL 바이너리를 별도로 설치해야 한다.
- **우리 PDF에서 시험할 것:** Poppler 바이너리임을 버전으로 확인한 뒤, 기본 모드로 뽑은 결과의 한글 단어 공백을 PyMuPDF 결과와 쪽별로 비교한다. 둘의 공백 수가 크게 다르면 원문에 공백 글자가 없는 PDF로 판단한다.
- **라이선스:** GPL-2.0-or-later
- **실행:** 조건부 예. conda-forge win-64 또는 oschwartz10612 빌드 설치 필요. 기존 Git Bash pdftotext는 Xpdf라 쓰면 안 됨
- **근거:**
  - [90] independent_benchmark · 2026-11 · https://github.com/py-pdf/benchmarks

## GitHub 상태 (2026-11-30, gh api 조회)
별 수는 인지도이며 정확도의 근거가 아니다.

| 저장소 | 별 | 최근 push | 생성 | 라이선스(GitHub 표기) |
|---|---|---|---|---|
| jsvine/pdfplumber | 10,940 | 2026-11-21 | 2015-08 | MIT |
| pymupdf/PyMuPDF | 11,222 | 2026-11-30 | 2012-10 | AGPL-3.0 |
| pymupdf/pymupdf4llm | 2,311 | 2026-11-26 | 2024-03 | AGPL-3.0 |
| opendataloader-project/opendataloader-pdf | 30,379 | 2026-11-30 | 2025-05 | Apache-2.0 |
| chrisryugj/kordoc | 3,177 | 2026-11-30 | 2026-03 | MIT |
| docling-project/docling | 71,210 | 2026-11-28 | 2024-07 | MIT |
| pypdfium2-team/pypdfium2 | 873 | 2026-11-14 | 2021-10 | 표기 없음 (조사 결과: Apache-2.0 또는 BSD-3) |
| pdfminer/pdfminer.six | 7,059 | 2026-11-23 | 2014-08 | MIT |
| camelot-dev/camelot | 3,862 | 2026-11-28 | 2019-07 | MIT |
| py-pdf/pypdf | 10,322 | 2026-11-30 | 2012-01 | 자동 판별 안 됨 (조사 결과: BSD-3) |
| opendatalab/MinerU | 84,526 | 2026-11-30 | 2024-02 | 자동 판별 안 됨 (자체 라이선스) |

## 핵심 근거 점검
- arXiv 2604.12047은 Crossref상 ICSE-SEIP '26 논문집 수록(DOI 10.1145/3786583.3786911). 영어 금융 문서 대상이고, 수집된 주장에 따르면 PyPDF2를 빼면 파서 간 차이가 작다 (표 질문 MRR: pdfplumber 0.807, PyMuPDF 0.782).

## 전체 파서 목록 (64개)
상태: shortlist = 검증·채점, later = 후순위, excluded = 제외. later와 excluded는 반박 검증을 하지 않았다.

| 파서 | 분류 | 상태 | 설명 | 이유 |
|---|---|---|---|---|
| PyMuPDF (get_text / find_tables) | text_layer | shortlist | MuPDF 기반 텍스트층 추출과 표 탐지. 빠르고 법률 문서 텍스트 정확도가 상위권이다. | DocLayNet Law 정렬도 0.9354(cred 75), py-pdf 96%(cred 90), 금융 RAG 중위(cred 100)로 텍스트 충실도 근거가 강하다. 다만 MuPDF가 한글 뒤 공백을 추론하지 않는 버그 보고(cred 35~40)와 2.0에서 레이아웃 분석이 기본으로 켜진 변경이 있어, 대상 PDF로 띄어쓰기와 버전 고정 결과를 검증해야 한다. 라이선스는 AGPL. |
| pymupdf4llm / PyMuPDF Layout (to_markdown) | layout_model | shortlist | PyMuPDF의 Markdown 출력과 CPU 레이아웃 모델. 이미 10쪽 시험을 마쳤다. | ParseBench 로컬 파서 중 내용 충실도가 가장 높다(75.25, cred 75). 반면 표 벤치마크에서는 21개 중 18위(cred 85), opendataloader-bench 0.732로 표 점수가 약하다. 기본값 use_ocr=True, header/footer=True라 원문 보존을 위해 설정을 확인해야 하고, 2.x에서 core로 통합되며 동작이 바뀌었다. |
| pdfplumber | table_tool | shortlist | pdfminer 위의 문자 좌표 기반 추출기. 영역 자르기, 중복 글자 제거, 표 셀 탐지를 지원한다. | 금융 RAG에서 6개 중 1위(표 MRR 0.807, cred 100), 한글 법률 문서에서 공동 1위(cred 50)다. 반면 py-pdf 74%, DocLayNet 정렬도 0.65(cred 75~90)로 평가가 엇갈린다. x_tolerance 기본값 때문에 공백이 사라지는 보고가 있고, dedupe_chars가 약관의 굵은 글씨 겹쳐찍기 중복을 막을 수 있어 검증 가치가 크다. |
| pdfminer.six | text_layer | shortlist | 순수 Python 텍스트층 추출기. CJK를 지원하고 청커가 바뀌어도 결과가 가장 안정적이다. | 금융 RAG 서술형 MRR 1위(0.646)에 청커 간 편차가 가장 작았다(cred 100). 한글 실험에서도 띄어쓰기를 잘 보존했다(cred 50). py-pdf 점수는 90%로 중간이다. 표 구조는 없다. |
| pypdfium2 | text_layer | shortlist | PDFium 바인딩. 가장 빠르고 BSD/Apache 라이선스다. | py-pdf 97%, DocLayNet Law F1 0.9839로 최상위다(cred 70~90). 금융 RAG 표 질문에서는 5위다(cred 100). 한글 규정 PDF에서 접힌 줄 끝의 공백이 사라지는 보고(cred 45)와 글리프를 따로 그린 PDF에서 공백이 빠지는 보고(cred 30)가 있다. 표 기능은 없다. |
| pypdf (구 PyPDF2) | text_layer | shortlist | 순수 Python 추출기. 의존성이 없고 BSD 라이선스다. | 규제 문서 RAG에서 Recall@10 최고(cred 85), py-pdf 97%(cred 90)다. 반면 구 PyPDF2는 금융 RAG 최하위(cred 100), 한글 실험에서도 최하위(cred 50)였다. pypdf 6.17 이상에서 한글 단어 중간 줄바꿈이 18,353곳으로 늘었다는 보고(cred 45)가 있어 버전별로 검증해야 한다. |
| Poppler pdftotext | text_layer | shortlist | Poppler의 CLI 텍스트 추출기. 한글 공백 비교 기준으로 쓸 만하다. | py-pdf 92%(cred 90)다. MuPDF가 한글 공백을 잃은 PDF에서 Poppler는 공백을 유지했다는 보고(cred 35~40)가 있어, 띄어쓰기 기준 출력으로 가치가 있다. Windows에서는 바이너리 설치가 필요하고 근거는 적다. |
| OpenDataLoader PDF (한컴) | text_layer | shortlist | Java 기반 로컬 파서. XY-Cut++ 읽기 순서와 머리말·꼬리말 제거 기능이 있고 하이브리드 AI 모드는 선택이다. | Java 21이 있어 바로 실행할 수 있고 CPU만으로 동작한다. 자체 벤치마크는 로컬 0.831이지만 표는 0.489이고, 경쟁사 ParseBench에서는 29.40이다. 한글 CID 오추출 버그(수정됨), 흰 글씨 숨은 값 중복, 줄끝 하이픈 삭제 같은 원문 변형 이력이 있어 검증이 필요하다. |
| kordoc | text_layer | shortlist | 한국 공공문서에 특화된 Node.js 파서. 표 rowspan/colspan 복원을 주장한다. | 자체 측정 글자 재현 99.887%, opendataloader-bench 0.965(cred 40)는 모두 독립 검증이 없다. 회귀 테스트에 쓰는 데이터라 블라인드 평가도 아니다. 줄 합치기 후처리가 원문을 바꿀 수 있고 가짜 표·글자 삭제 버그 이력이 있다. 한국어 특화라 근거는 약해도 검증할 가치가 있다. |
| Docling | layout_model | shortlist | IBM의 레이아웃·TableFormer 기반 문서 변환기. 이미 10쪽 시험을 마쳤다. | 표 TEDS가 가장 좋은 축에 들고(cred 75~85) opendataloader-bench 0.882다. 반면 ParseBench 내용 충실도는 66.9다. 한글 줄바꿈마다 공백을 넣는 동작(PR #4810, cred 90), docling-parse의 CJK 글자 분리 회귀, 병합 셀 반복 출력 같은 원문 변형 위험이 구체적으로 보고돼 있다. CPU 속도 근거도 서로 다르다. |
| MinerU | layout_model | shortlist | OpenDataLab의 파이프라인/VLM 파서. 4.x에는 텍스트층만 읽는 flash/txt 모드가 있다. | 한국어 근거가 극단적으로 엇갈린다. 2.5 버전은 MDPBench 한국어 최하위(cred 80~85), RCPS 0.046이다. 반면 4.x는 KoOCR-Bench 0.7523으로 3위다(cred 75). 4.x flash 모드는 CPU와 텍스트층만으로 돈다고 문서에 나오지만, 표 품질과 Windows 설치 문제는 확인되지 않았다. |
| Camelot | table_tool | shortlist | 선 있는 표(lattice) 전용 추출기. 병합 셀을 처리하는 옵션이 있다. | 법률 문서 표 탐지에서 규칙 기반 도구 중 정밀도가 가장 높다(0.887, 재현율 0.247, cred 75). 2.x부터 pdfium 백엔드라 Ghostscript가 필요 없다. copy_text는 원문을 복제하므로 passage 구성에서 주의해야 한다. 부록 표 전용 보조 도구로 검증할 가치가 있다. |
| Upstage Document Parse | commercial_api | shortlist | 한국 업체의 문서 파싱 API. HTML 표를 출력하고 Enhanced 모드는 VLM이다. | 한국어 표 처리가 RAG에 편하다는 정성 평가(cred 45~55)가 있다. 하지만 한국어 계약서 벤치마크에서는 텍스트층 대비 CER이 0.18(Standard)과 0.27(Enhanced)이고, 병합 셀 내용이 중복 삽입됐다(cred 100). 파일 업로드가 필요하고 비용은 약 1.5~3달러다. 상용 API를 대표해 원문 보존 여부를 검증할 후보다. |
| pdftext (datalab) | text_layer | later | pypdfium2 위에 만든 텍스트 추출기. CJK를 지원한다고 밝힌다. | PyMuPDF 출력과 97.54% 일치한다는 근거(cred 25~80)뿐이고, pypdfium2와 겹치며 표 기능이 없다. pypdfium2의 공백 문제를 보정하는지 확인할 때 추가로 시험한다. |
| Apache Tika | text_layer | later | Java 범용 추출기. PDF는 내부에서 PDFBox를 쓴다. | py-pdf 95%(cred 90)이지만 한국어와 표 근거가 없다. 다른 텍스트층 도구와 역할이 겹친다. |
| pdf-inspector (Firecrawl) | text_layer | later | Rust 기반 PDF 분류·추출기. ToUnicode로 CID 폰트를 해독한다. | 한국 공공 PDF 5건에서 한글 깨짐 없이 매우 빨랐다는 개인 블로그(cred 55)가 있다. 하지만 OCR 필요 여부 오판으로 글자가 깨진 사례가 있고, ParseBench 26.59(cred 75)다. 근거가 얇다. |
| pdf_oxide | text_layer | later | Rust 기반 PDF 추출기. Python 휠을 제공한다. | 한글 공백 억제 버그(수정됨)와 표 헤더 글자 누락 등 회귀가 잦다(cred 35~55). 안정성 근거가 부족하다. |
| LiteParse (LlamaIndex) | text_layer | later | PDFium 기반 공간 배치 텍스트 추출기. 선택적으로 OCR을 쓴다. | 자체 README 수치와 opendataloader-bench(0.576, 표 0)가 크게 다르다. 촘촘한 표가 약점이라고 저자가 직접 밝혔고 한국어 근거가 없다. |
| Warp Ingest | text_layer | later | ParseBench 로컬 항목에만 나오는 파서. | ParseBench 표 57.50(cred 75) 외에는 정보가 없다. 근거가 얇아 보류한다. |
| PDFgyeol | layout_model | later | 보험약관 읽기 순서를 시험한 설계 단계의 한국 저장소. | 보험약관 6쪽에서 PyMuPDF와 pdfplumber보다 낫다는 자체 평가(cred 30)뿐이고 별 1개짜리 초기 단계다. 근거는 얇지만 도메인이 같아 참고용으로 둔다. |
| ChunkNorris | other | later | PyMuPDF 위에 만든 휴리스틱 파서 겸 청커. | 자체 청커와 쓸 때만 우위가 있었다(cred 50, 저자 자체 평가). 파서 자체로는 PyMuPDF와 겹친다. |
| tabula-py | table_tool | later | Java Tabula 기반 표 추출기. | 법률 문서 표 탐지 F1 0.196으로 Camelot보다 낮다(cred 75). |
| gmft | table_tool | later | TATR로 표를 찾고 텍스트층에서 셀 글자를 읽는 CPU 도구. | 원문 텍스트를 쓰는 점은 좋다. 하지만 병합 셀을 실패 유형으로 명시했고 쪽당 약 1.4초다. 표 추출을 따로 개선할 때 후보로 둔다. |
| Table Transformer (TATR) | table_tool | later | Microsoft의 표 탐지·구조 인식 모델. | 법률 문서 표 탐지 F1 0.489로 규칙 기반보다 낫지만 재현율이 0.38이다(cred 75). 독립 파서가 아니라 구성 요소다. |
| Marker (datalab) | layout_model | later | Surya 모델 기반 PDF→Markdown 변환기. no_ocr/fast 모드는 CPU로 돈다. | OHRBench 법률 77.1(cred 80) 같은 긍정 근거가 있다. 반면 no_ocr 모드에서 디지털 표 9/68의 글자가 사라지는 버그(cred 50), 커뮤니티 RAG 최하위(cred 45), CPU에서 쪽당 16초 이상(cred 50)이 보고됐다. 가중치 라이선스에도 제한이 있다. |
| Unstructured (OSS / API) | framework_wrapper | later | 여러 파서를 감싼 문서 분할 프레임워크와 호스팅 API. | 금융 RAG 3위지만 쪽당 1.9초에 GPU를 썼다(cred 100). tesseract/poppler 시스템 의존성이 필요하다. 텍스트층 도구보다 나은 점이 보이지 않는다. |
| Kreuzberg / Xberg | framework_wrapper | later | 다중 형식 추출 프레임워크. 4.x는 유지보수 종료 예정이다. | 4.x는 2026년 말까지만 보안 수정을 받고, Xberg는 PDF 백엔드를 밝히지 않는다(cred 90). 성능 근거는 제3자 0.689(cred 10)뿐이다. |
| Hancom Data Loader (기업판) | commercial_api | later | OpenDataLoader의 상용판. 병합 셀 처리를 명시한다. | README에 병합 셀 처리는 기업판 기능이라고만 나온다(cred 90). 가격, 접근 방법, 성능 근거가 없다. |
| Mistral OCR 4.1 | commercial_api | later | Mistral의 OCR API. 표 HTML과 머리말 분리 기능이 있다. | KoOCR-Bench 1위(0.7734, cred 75)다. 반면 한국어 계약서 CER 0.20(cred 100), 없는 표를 지어낸 사례(cred 55), 기본 30일 보관이 걸린다. 텍스트층을 쓰는지 문서에 나오지 않는다. |
| Claude PDF 입력 (Anthropic API) | commercial_api | later | 쪽 이미지와 추출 텍스트를 함께 넣어 모델이 생성하는 방식. | 한국어 계약서에서 CER 0.044, 표 TEDS 0.789로 최고다(cred 100). 하지만 출력이 모델 생성이라 원문을 그대로 쓰는 규칙과 맞지 않는다. 표를 통째로 빠뜨린 사례(cred 85)도 있다. 표 구조 참고용 정도로만 쓸 수 있다. |
| Gemini API PDF 입력 | commercial_api | later | Google Gemini의 PDF 입력. 내장 텍스트를 함께 쓴다. | 생성형 출력이다. 무료 등급은 입력을 제품 개선에 쓴다(cred 90). RECITATION으로 전사를 거부하는 사례(cred 0)도 있다. |
| LlamaParse (LlamaCloud) | commercial_api | later | LlamaIndex의 파싱 API. 매달 1만 크레딧이 무료다. | 자사 ParseBench 1위(cred 40~65)지만 판매사 벤치마크다. 한국어는 CLOVA와 Upstage보다 약했다(cred 55). PulseBench 한국어 표 0.804다. 가입과 업로드가 필요하다. |
| Azure AI Document Intelligence (Layout) | commercial_api | later | Microsoft의 레이아웃 API. 머리말 역할과 columnSpan을 출력한다. | 한국어를 지원하고 294쪽에 약 2.94달러다. 무료 F0는 PDF당 2쪽뿐이다. ParseBench 내용 충실도 84.9(cred 65), 한국어 표 0.742(cred 65)다. OCR 기반이다. |
| Google Document AI Layout Parser | commercial_api | later | Google의 레이아웃 파서. v1.5부터 Gemini 기반이다. | 한국어를 지원한다. 쪽 넘김 표가 둘로 나뉠 수 있다고 문서에 나오고, 디지털 텍스트를 그대로 쓰는지 불명이다. ParseBench 50.4다. |
| AWS Textract | commercial_api | later | AWS의 OCR·표 API. | PulseBench 한국어 표 0.254로 매우 낮다(cred 65). 기본 설정에서 입력을 개선에 쓸 수 있다. |
| Reducto | commercial_api | later | 상용 파싱 API. 150달러 무료 크레딧이 있다. | PulseBench 한국어 표 0.835(cred 65)다. 보관 정책과 한국어 지원이 확인되지 않았다. |
| Datalab API (호스팅 Marker/Chandra) | commercial_api | later | Marker와 Chandra의 호스팅 API. | 가격은 확인했지만 한국어와 텍스트층 동작은 확인하지 못했다(cred 90). |
| Adobe PDF Extract API | commercial_api | later | Adobe의 구조 추출 API. 무료 등급으로 294쪽을 처리할 수 있다. | 공식 문서상 영어에 최적화돼 있고 한국어 지원을 밝히지 않는다(cred 80). 근거가 얇다. |
| Cohere Parse 5 | commercial_api | later | 2.3B VLM 기반 파싱 API. | 제3자 요약(cred 0)뿐이다. 이미지 입력만 받는다는 언급이 있다. |
| Pulse Ultra 2 | commercial_api | later | Pulse의 파싱 API. | 한국어 표 0.941로 1위지만 자사 벤치마크다(cred 65). 접근 방법과 원문 보존 여부를 모른다. |
| Extend Parse | commercial_api | later | 상용 파싱 API. | ParseBench 수치(cred 55~65)뿐이고 한국어 근거가 없다. |
| LandingAI ADE | commercial_api | later | 상용 문서 추출 API. | ParseBench 45.2(cred 65)뿐이다. |
| Nutrient | commercial_api | later | 상용 PDF SDK. | opendataloader-bench 0.885(cred 40)뿐이다. |
| schift-ocr | commercial_api | later | KoOCR-Bench를 공개한 회사의 OCR. | 자사 벤치마크 2위다(cred 75). OCR이라 원문 보존 면에서 불리하다. |
| OpenDocKit | other | later | 제3자 문서 파서. | opendataloader-bench 0.877이라는 제3자 PR(cred 10)뿐이다. |
| MarkItDown | framework_wrapper | excluded | Microsoft의 문서→Markdown 래퍼. 이미 10쪽 시험을 마쳤다. | 소스 코드상 단어를 다시 이어 붙이고 행을 5pt 격자로 묶어 원문을 바꾼다(cred 90). 표가 분리되는 이슈(cred 50)가 있고 벤치마크 두 곳에서 최하위권이다. 원문 보존 요구와 맞지 않는다. |
| PaddleOCR PP-StructureV3 / PP-OCRv5 | ocr | excluded | Baidu의 OCR·레이아웃 파이프라인. | 이미지를 인식하는 방식이라 텍스트층 원문을 다시 만들어 오류가 생긴다(cred 60~90). CPU에서 RSS 6.4GB(cred 45), 3.7.0 CPU 경로 충돌(cred 90), MDPBench 한국어 중위권이다. |
| PaddleOCR-VL | vlm_local | excluded | 0.9B 문서 VLM. | 생성형 모델이라 글자를 바꿀 수 있고(FaithC4, cred 80) 실질적으로 GPU가 필요하다. 한국어 점수는 높지만 원문 보존 요구에 맞지 않는다. |
| Naver CLOVA OCR | ocr | excluded | 네이버의 한국어 OCR API. | 한국어 텍스트 CER 0.045로 우수하다(cred 100). 하지만 OCR이라 텍스트층보다 원문 오류가 생기고 표 TEDS가 최하위다. born-digital PDF에서 쓸 이유가 약하다. |
| Tesseract | ocr | excluded | 오픈소스 OCR 엔진. | 깨끗한 한국어에서도 WER 약 40%다(cred 80). |
| olmOCR | vlm_local | excluded | AllenAI의 7B 문서 VLM. | VRAM 12GB 이상의 NVIDIA GPU가 필요하다(cred 90). 표를 통째로 빠뜨리는 사례도 있다(cred 85). |
| dots.ocr / dots.mocr | vlm_local | excluded | rednote의 문서 VLM. | MDPBench 한국어 75.0으로 높지만 GPU(vLLM)가 사실상 전제다. 생성형이라 원문 변형 위험이 있다. |
| Nougat | vlm_local | excluded | Meta의 논문 전용 OCR 모델. | 영어 논문용이고 비라틴 문자는 안 된다고 공식 FAQ에 나온다. 가중치는 비상업 라이선스다(cred 80). |
| GROBID | other | excluded | 학술 논문 구조화 도구. | 과학 논문 전용이고 Windows 지원을 보장하지 않는다(cred 80). |
| Granite-Docling / SmolDocling | vlm_local | excluded | Docling 계열의 소형 문서 VLM. | CPU에서 쪽당 약 100초가 걸리고 한국어가 깨진다(cred 40). 반복 루프 보고도 있다. |
| WigtnOCR | vlm_local | excluded | Qwen3-VL-2B를 파인튜닝한 한국어 문서 VLM. | 검색 지표로 파서를 골라야 한다는 논문의 주장은 참고할 만하다(cred 75). 모델 자체는 GPU용 VLM이고 생성형이다. |
| Unlimited-OCR-2 | vlm_local | excluded | 오픈 웨이트 OCR VLM. | 한국어에서 '없'을 '있'으로 바꾸는 의미 반전 오류가 보고됐다(cred 55). 약관에서는 치명적이다. |
| LightOnOCR-3 | vlm_local | excluded | 4B 문서 VLM. | ParseBench 75.34로 높지만 생성형이고 CPU 실행 가능성 근거가 없다(cred 75). |
| Chandra-ocr-2 | vlm_local | excluded | Datalab의 문서 VLM. | ParseBench 표 89.20이지만 생성형이고 GPU가 전제다. 호스팅판은 Datalab API 항목을 본다. |
| HunyuanOCR | vlm_local | excluded | Tencent의 OCR VLM. | MORE 한국어 98.46(cred 80)이지만 이미지 OCR 벤치마크이고 GPU용 생성형 모델이다. |
| DeepSeek-OCR | vlm_local | excluded | DeepSeek의 OCR VLM. | MORE 한국어 94.79이지만 생성형이다. 쪽당 에너지가 Docling의 약 50배다(cred 70). |
| Qwen3-VL (범용 VLM) | vlm_local | excluded | Alibaba의 범용 VLM. | 범용 VLM은 텍스트를 그럴듯하게 고쳐 쓰는 경향이 가장 크다(FaithC4, cred 80). |
| MonkeyOCR | vlm_local | excluded | 문서 파싱 VLM. | 표 TEDS가 높지만(cred 85) 한국어 근거가 없고 GPU용 생성형 모델이다. |
| Granite Vision 4.1 | vlm_local | excluded | IBM의 4B 비전 모델. | ParseBench 내용 충실도 64.43으로 낮다(cred 75). |

## 총괄의 요점 (조사 시점 판단)
- 가중 점수로 본 우선순위(이 PDF 기준): 1) pdfplumber 약 76점, 2) PyMuPDF get_text/find_tables 약 75.5점, 3) kordoc과 OpenDataLoader PDF 로컬 모드 각 약 70점, 4) Docling 약 66.5점(표 보조), 5) pymupdf4llm과 pypdfium2 약 65.5점, 6) pdfminer.six 약 64점, 7) Poppler pdftotext 약 59점(공백 교차 검증용), 8) MinerU 약 57점, pypdf 약 56.5점, Upstage 약 55점. Camelot은 근거 있는 항목만으로 약 69점이지만 한글 근거가 없어 표 전용 보조로만 본다.
- 이 대회는 원문 글자 2-gram 70% 일치로 채점하므로 '글자를 바꾸지 않는 것'이 레이아웃 품질보다 중요하다. 텍스트층을 그대로 읽는 PyMuPDF와 pdfplumber를 주 파서 후보로 두고, 생성형 VLM과 OCR(Upstage enhanced, MinerU VLM, 범용 VLM)은 원문 변형 위험 때문에 후순위다(FaithC4, 의미 반전 사례).
- 가장 먼저 확인할 것은 이 PDF의 텍스트층에 실제 공백 글자가 있는지다. 있으면 MuPDF의 한글 합성 공백 버그와 pdfplumber x_tolerance 위험이 거의 사라지고, 없으면 Poppler와 비교해 공백 복원 전략을 정해야 한다.
- 보험 약관에서는 굵은 글씨 겹쳐찍기로 '질 질병 병' 같은 글자 중복이 수백 건 생긴 사례가 있다(파서 미상). PyMuPDF는 TEXT_COLLECT_STYLES, pdfplumber는 dedupe_chars로 대응할 수 있으니 중복 수를 세어 비교한다.
- 머리말·꼬리말 자동 제거(pymupdf4llm header=False, OpenDataLoader 기본값, kordoc 기본값, MinerU Markdown)는 쪽 첫 줄이나 제n조 제목을 지울 위험이 보고되거나 추론된다. 자동 제거 대신 좌표 기준 잘라내기를 쓰거나 제거 전후 결과를 비교한다.
- 병합 셀 표는 PyMuPDF find_tables(refine=True)가 colspan/rowspan을 복원한다는 점이 새로 확인됐다. pdfplumber는 bbox 우회, Camelot은 shift_text, Docling은 HTML 내보내기로 처리할 수 있다. Markdown 변환은 병합 셀을 반복하는 경우가 많아(Docling, Upstage) passage 원문성에 불리하다.
- 권장 다음 단계: 대표 쪽 10~20쪽(본문, 부표, 아이콘·QR 쪽)에 PyMuPDF, pdfplumber, pypdfium2, Poppler, kordoc, OpenDataLoader를 돌려 공백 비율, 중복 글자 수, 조항 제목 보존, 표 셀 구조를 같은 표로 비교한 뒤, 상위 1~2개로 자체 평가셋 검색 점수를 비교한다.

## 서로 충돌하는 근거
- pdfplumber: 금융 RAG 1위(cred 100)와 한글 법률 문서 공동 1위(cred 50)에 맞서 py-pdf 74%(cred 90), DocLayNet Law 정렬도 0.65(cred 75)라는 낮은 평가가 있다. 텍스트 품질 벤치마크와 검색 성능이 다른 방향을 가리킨다. 원인은 공백(x_tolerance)과 순서 처리 차이로 추정된다.
- PyMuPDF: DocLayNet과 py-pdf에서 텍스트 정확도 최상위(cred 75~90)지만, 한글 뒤 공백이 사라지는 MuPDF 버그 보고(cred 35~40)와 한글 실험 하위권(cred 50)이 있다. ParseBench 종합 16점은 형식 항목 때문에 생긴 수치라 직접 비교할 수 없다.
- pypdf: 규제 문서 RAG Recall@10 최고(cred 85)와 py-pdf 97%(cred 90)가 있는 반면, 구 PyPDF2는 금융 RAG와 한글 실험에서 최하위(cred 50~100)였다. 최신 6.17 이상에서는 한글 단어 중간 줄바꿈이 급증했다(cred 45). 버전마다 결과가 다르다.
- pypdfium2: 텍스트 정확도는 최상위(cred 70~90)지만 금융 RAG 표 질문 5위(cred 100)이고, 한글 줄끝 공백 손실(cred 45)과 Docling 팀의 기각(cred 45)이 있다.
- pdfminer.six: py-pdf 90%로 중간이지만 금융 RAG 서술형 1위이고 가장 안정적이었다(cred 100).
- Docling: 표 TEDS 최상위(cred 75~85)와 opendataloader-bench 0.882(cred 40)에 비해 ParseBench 내용 충실도는 66.9(cred 65~75), READoc-GitHub에서는 최하위(cred 55)다. 한글 줄바꿈 공백 삽입과 CJK 글자 분리 같은 원문 변형 보고(cred 35~90)가 있다.
- Docling CPU 속도: 쪽당 3.1초(Docling 논문, x86), 0.32초(M3 커뮤니티), 60쪽 229~244초(약 4초/쪽, 마케팅 cred 10)로 서로 다르다.
- MinerU: MDPBench 한국어 최하위(2.5, cred 80~85)와 RCPS 0.046(cred 50) 대 KoOCR-Bench mineru-4 0.7523으로 3위(cred 75). 버전(2.5 대 4.x)과 모드 차이로 보인다.
- MDPBench 수치 자체가 연구자 간에 다르게 읽혔다. MinerU 파이프라인 한국어 24.5 대 6.8, PP-StructureV3 56.2 대 15.4, PaddleOCR-VL-1.5 69.5 대 86.0(claim 82·83 대 89). 표를 평탄화해 읽다가 생긴 오류일 가능성이 있다.
- OpenDataLoader PDF: 자체 벤치마크 로컬 0.831(cred 40) 대 경쟁사 ParseBench 29.40(cred 75)이다. 두 벤치마크 모두 판매사가 운영하고, 로컬 모드 표 점수는 양쪽에서 낮다.
- kordoc: 자체 측정 99.9% 수준과 opendataloader-bench 0.965(cred 40)는 회귀 테스트 데이터를 쓴 결과다. 독립 검증이 없고 버그 이력(cred 60~90)이 있다.
- PyMuPDF4LLM: ParseBench 로컬 내용 충실도 1위(cred 75)와 PDF 표 벤치마크 18/21위(cred 85), opendataloader-bench 0.732(cred 40)가 맞선다. 벤치마크 신뢰성 메타 분석의 저자는 PyMuPDF 판매사(Artifex)와 계약한 사람이다(cred 40).
- Marker: OHRBench 법률 77.1(cred 80)과 역사 문헌 98.7%(cred 70) 대 커뮤니티 RAG 최하위(no_ocr, cred 45)와 디지털 표 글자 소실 버그(cred 50). 속도도 판매사 23.6쪽/초 대 경쟁사 16초 이상/쪽, 53.9초/쪽으로 크게 다르다.
- LiteParse: 자체 README에서는 ODL과 pdf-inspector보다 우위라고 하지만 opendataloader-bench는 0.576(표 0), 갱신된 포크는 0.873, Datalab 실행은 20.4다. 측정마다 크게 다르다.
- Upstage Document Parse: 한국어 RAG에 가장 편하다는 정성 평가(cred 45~55)와 자사 DP-Bench TEDS 96(cred 10) 대 한국어 계약서 CER 0.18~0.27, 병합 셀 중복(cred 100). Enhanced는 텍스트에서 Standard보다 오히려 나빴다.
- Upstage 가격: 정가 Standard 0.01달러/쪽과 페이지에 함께 있는 날짜 붙은 0.005달러 요율이 서로 다르다.
- Mistral OCR: KoOCR-Bench 1위(cred 75) 대 한국어 계약서 CER 0.20(cred 100), 없는 표를 지어낸 사례(cred 55), 값 날조 3건(cred 55).
- LlamaParse: 자사 ParseBench 1위(cred 40~65) 대 한국어 정성 평가 열세(cred 55), PulseBench 한국어 표 4위(cred 65). Agentic Plus 크레딧도 쪽당 25와 45로 출처마다 다르다.
- Claude PDF 입력: 한국어 계약서 CER과 표 최고(cred 100) 대 표를 통째로 빠뜨린 사례(Sonnet 4.6, cred 85). 출력이 모델 생성이라 원문 보존 규칙과 충돌한다.
- 범용 VLM과 OCR 계열: 한국어 OCR 벤치마크(MORE, KoOCR, MDPBench)의 높은 점수 대 FaithC4의 '그럴듯하게 고쳐 쓰기'(cred 80)와 의미 반전 사례(cred 55). born-digital 텍스트층보다 원문 충실도가 떨어진다는 점은 여러 출처에서 일치한다.

## 조사의 한계
- 이 PDF(294쪽 치아보험 약관)로 파서를 맞대결시킨 실험은 하지 않았다. 모든 점수는 외부 자료와 소스 읽기에 근거한 추정이며 실제 순위는 다를 수 있다.
- 한글 born-digital 텍스트층 추출을 정량 비교한 독립 벤치마크는 찾지 못했다. AutoRAG 한글 실험(2024-06)은 눈으로 본 정성 비교이고 구버전이다. 대부분의 수치(py-pdf, DocLayNet, 금융 RAG, ParseBench)는 영어 문서 결과다.
- 한국어 수치 중 상당수는 이미지 OCR 벤치마크(MDPBench, KoOCR-Bench, 계약서 CER)라 텍스트층 추출 품질로 옮길 수 없다.
- kordoc, OpenDataLoader, Upstage, LlamaParse 관련 벤치마크 다수는 판매사나 저자가 직접 운영한 것이다. 벤치마크 신뢰성 메타 분석에서도 발행자가 1위인 경우가 33개 중 29개였다(그 분석의 저자도 Artifex와 계약 관계).
- 속도 수치는 Apple M 시리즈나 다른 x86 장비 기준이다. 이 노트북(i7-1195G7, 4코어, GPU 없음)에서 294쪽을 실측한 값은 없다. 특히 Docling의 OCR 끈 4코어 x86 속도는 미확인이다.
- 소스 코드 해석에 근거한 판단(MuPDF may_add_space 범위, OpenDataLoader 줄 합치기, Docling sanitize_text, pymupdf4llm OCR 발동 조건)은 실행으로 확인하지 않았다.
- AGPL(PyMuPDF)과 MinerU 라이선스 조건이 수업 코드 제출에 미치는 영향은 법률 해석이 필요해 확정하지 않았다. 대회 규칙의 라이선스 조건도 조사 범위 밖이다.
- PyMuPDF find_tables(refine=True), pdfplumber 병합 셀 우회, Camelot의 한글 셀 정확도는 실제 표로 시험하지 않았다.
- 검증 단계에서 다룬 13개 파서만 점수를 매겼다. Marker, LiteParse, pdf-inspector, pdf_oxide, gmft, Unstructured, 기타 상용 API는 근거가 적거나 이 환경(CPU, 원문 보존)에 맞지 않아 최종 평가에서 뺐다.
- 이번 단계에서는 새 웹 검색을 하지 않았다. 앞 단계에서 연구자들이 모은 주장과 검증 결과를 종합한 것이다.
