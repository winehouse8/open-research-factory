# 실험 명령

`orf`는 `"$ORF_BIN"`이다. 명령 끝에 `--json`을 붙인다. 미완료 시도부터 확인한다. 도구가 시작(running)을 알린 시도는 인계 후에도 같은 도구에서 해당 시도의 종료(ended)와 결과를 확인한 뒤에만 finish한다. 연구자가 종료 신호를 대신 보내지 않는다. 도구가 상태를 알리지 않으면 실행 상태와 로그로 종료를 확인한다. 종료가 불명확하면 점유를 유지하고 확인을 요청한다. ended가 기록되면 전용 자원은 반납된다. 결과는 같은 시도에 보고한다. 제출 오류나 인계 때문에 같은 측정을 반복하지 않는다.

1. 실험의 `code/`를 커밋한다. `orf agent start 실험ID --gap "가장 가까운 결과의 출처·위치와 남은 의문" --compare 비교 --control 대조군 --criterion 판정기준 --code 판본 --input 입력`으로 계획을 남긴다. benchmark는 입력에 dataset 판본과 split, 대조군에 baseline, 판정 기준에 metric을 명시한다.
2. 같은 계획의 재시도는 `orf agent start 실험ID --code 판본 --input 입력`으로 새 시도를 받는다. 설계가 바뀌면 원래 코드를 보존하고 새 실험의 계획에 `--previous 원실험ID`를 붙인다. 전용 자원이 필요할 때만 start에 `--resource 이름`을 더한다.
3. 본 측정 전에 `orf agent observe --source 시도ID --text "두 설명을 구별할 작은 사례와 실제 관측"`을 남긴다.
4. 종료를 확인하고 측정 CSV를 커밋한다. `orf agent finish 시도ID --outcome 분류 --log 위치 --result 관측`으로 시도마다 보고한다. 분류는 관측, 판별력 부족, 실행 실패, 무효, 중단 중 하나다. `equal_columns`는 모든 행에서 값이 같은 열이다. 측정 경로를 대조한다.

실험별 시도 로그를 보존한다. 문서의 `x-rf-results`와 재분석 보고는 `orf agent guide`의 실험 시도를 참조한다.
