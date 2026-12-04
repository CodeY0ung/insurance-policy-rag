@echo off
rem 챗봇 실행: 8단계 흐름(Haiku) + 소프트 차단 + 로컬 Qwen 재정렬(후보 10, GPU는 Qwen만, 검색은 CPU). 주소 http://127.0.0.1:8000
set HF_HUB_OFFLINE=1
set RAG_DEVICE=cpu
set RAG_EMBED_DEVICE=cpu
.venv-gpu\Scripts\python.exe -I -X utf8 chatbot\server.py 8000
