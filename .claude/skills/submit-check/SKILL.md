---
name: submit-check
description: 대회 리더보드에 올리기 전에 submission.json을 검사한다. 제출 파일을 만들었거나 제출하려 할 때 사용한다.
---

# 제출 전 점검

1. 형식 검사를 실행한다. 실패하면 여기서 멈춘다.
   `.venv\Scripts\python.exe scripts\check_submission.py contest\submission.json contest\submission_template.json`
2. 제출 파일을 만든 코드를 다시 실행해 같은 결과가 나오는지 확인한다.
3. 코드에 질문별 분기나 하드코딩이 없는지 확인한다.
4. `docs/run_log.md`에 자체 평가 점수가 있고, 직전 채택 버전보다 좋아졌는지 확인한다.
5. 오늘 남은 제출 횟수(하루 5회)를 사용자에게 확인한다.
6. 파일 경로와 변경 요약을 알려 준다. 업로드는 사용자가 한다.
7. 사용자가 리더보드 점수를 알려 주면 run_log에 적고 자체 평가와 방향이 같은지 비교한다.
