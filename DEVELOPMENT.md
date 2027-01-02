# 개발과 검증

## 배정부터 결과 반영까지

1. `src/runtime.rs`가 재개 가능한 과제부터 실행한다. 연구자 자리가 남으면 Director 한 명을 새 세션으로 호출한다.
2. `src/director.rs`가 최근 선택과 직전 판단 이후의 변경을 제공한다. Director가 의문과 선택 이유를 제안한다. `src/selection.rs`는 실행 가능한 활동과 대상만 확인한다. 과제와 가설 점유는 제안별로 같은 SQLite 트랜잭션에 저장한다.
3. `src/task.rs`가 지금 실행 중인 담당자의 명령과 이력을 관리한다. Researcher가 과제별 Git 사본에 작업하고 한 명의 Research Reviewer가 결과와 반례를 확인한다. 보완은 같은 과제로 돌아온다.
4. `src/submission.rs`가 제출 시점, `src/merge.rs`가 통합 시점의 기준을 확인한다. 검토한 판본만 로컬 `main`에 반영한다. 다음 배정에서 원래 의문과 검토된 답을 대조한다.

검토된 지식은 Git에, 과제와 설정은 SQLite에 남는다. Director의 전략은 배정이나 보류가 확정될 때 SQLite에 함께 저장된다. 서버 상태 폴더의 `strategies/<연구실 이름>/strategy.md`는 이 전략을 읽기 위한 파일이다. 새 연구실로 시작한다. 이전 형식의 DB와 작업 사본을 가져오지 않는다.

검토 원문은 과제 이력과 별도로 저장한다. 새 서버는 기존 원문과 압축한 원문을 함께 읽는다. 새 판정을 저장한 뒤에는 압축을 지원하지 않는 서버로 DB를 열지 않는다. 복구할 때는 서로 맞는 서버와 운영 상태를 사용한다.

## 시나리오 시험

- `python3 tests/demo.py`로 합성 연구실을 연다. 첫 검토에서 표본 중복을 찾고 보완한다. 반영 직후 서버가 중단돼도 같은 과제를 복구한다. 다음 Director가 수정된 평균을 확인하고 후속 연구를 고른다.
- `python3 tests/run.py Director`로 같은 질문의 병행 조사, 배정 도중 중단과 설정 변경, 최근 선택, 논문 제안, 다른 과제의 관측이 질문을 바꾼 경우를 확인한다. 웹 시험 도구가 필요하다.
- `python3 tests/run.py 4.12`로 전제의 반증이 어느 논증에 영향을 주는지 확인한다. 후속 가설의 판정은 독립 검토 전까지 유지한다.

모의 시험은 역할의 판단을 합성 입력으로 제공한다. `ORF_DRIVER`는 디버그 빌드에서만 수동 신호와 재시도를 재현하는 시험용이다. 일반 가동은 역할 프로그램과 공용 API를 사용한다.

## 전체 요구사항 검증

`tests/run.py`가 명세의 모든 활성 ID를 읽어 실행한 시험에 연결한다. 미연결 ID, 알 수 없는 ID, 시험 실패를 구분한다.

1. `README.md`의 개발 도구와 웹 시험 도구를 준비한다. 외부 모델 없이 실행하려면 `python3 tests/run.py`를 사용한다.
2. 전체 검증에는 macOS의 Swift·PDFKit, curl, llama.cpp의 `llama-server`, 기존 ChatGPT 구독으로 로그인한 Codex CLI가 필요하다. `codex login status`로 로그인 여부를 확인한다. 자동 시험이 로그인하거나 새 키를 만들지 않는다.
3. [Qwen 공개 모델](https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF)을 준비하고 아래 명령을 실행한다. 약 491 MB이며 파일 해시는 시험에서도 대조한다.

```sh
export ORF_GGUF="$PWD/target/qwen-test.gguf"
mkdir -p target
curl --fail --location --proto '=https' \
  https://huggingface.co/Qwen/Qwen2.5-0.5B-Instruct-GGUF/resolve/9217f5db79a29953eb74d5343926648285ec7e67/qwen2.5-0.5b-instruct-q4_k_m.gguf \
  -o "$ORF_GGUF"
cargo fmt --check
cargo clippy --locked --all-targets -- -D warnings
python3 tests/run.py --live
```

**실환경 시험은 구독 사용량을 소비한다.** 실제 Director 배정 시험에서 역할별 설정을 확인하려면 `ORF_TEST_CODEX_MODEL`과 `ORF_TEST_CODEX_EFFORT`에 시험 계정에서 선택 가능한 조합을 지정한다. 합성 목적, 역할 지침, 직전 결과와 공개 논문 일부가 제공자에게 전달된다. 실제 연구실과 개인 자료는 쓰지 않는다. `--live`가 없으면 다섯 가지 시험이 미실행으로 남는다. 모델 호출만 실행하려면 `python3 tests/run.py --live 실환경`을 쓴다.

같은 구독을 운영 중인 연구실과 공유하면 요청이 몰릴 수 있다. 예를 들어 `ORF_LIVE_INTERVAL_SECONDS=25 python3 tests/run.py --live`는 공개 논문 조사 시험에서 실제 역할 호출의 시작 간격을 최소 25초로 둔다. 기본값은 0초다. 운영 연구의 속도와 시험의 판정 기준은 그대로 유지한다. 요청이 거절되면 시험은 실패로 남는다.

| 시험 | 확인하는 내용 |
|---|---|
| 7.06 | 실제 Codex Director가 합성 연구실에서 새 과제를 배정하고 선택 이유를 남기는지 확인 |
| 3.10 | 웹의 기존 구독 연결과 로컬 모델 API 선택, 연구자와 검토자의 서로 다른 요청과 응답 |
| 3.11 | PI가 제공한 논문에서 출발해 기존 기록이 없을 때와 있을 때 연구 질문 발굴 |
| 3.12 | 같은 질문에 가설이 없을 때와 이미 있을 때 기존 기록과 공개 근거를 비교 |
| 6.07 | 원문 주소 누락을 검토자가 발견해 같은 과제에서 보완, 새 세션의 이전 판본 재사용, 웹·CLI·병합 결과 대조 |

3.11·3.12·6.07은 **한 실행 안에서 같은 네 사이클을 세 관점으로 검사**한다. 두 역할은 별도 프로세스와 새 모델 세션을 쓴다. 이 시나리오에서는 시험 드라이버가 네 차례의 연구 종류와 공개 자료 범위를 정한다. [Lee 외](https://aclanthology.org/2022.acl-long.577/)와 [Barz·Denzler](https://arxiv.org/abs/1902.00423)의 PDF를 매 사이클 내려받고 지정한 쪽의 일부를 발췌한다. 모델이 결과 해석, 한계, 질문과 예측, 보완 및 승인 판정을 생성한다. 첫 제출에 두 번째 원문 주소를 고의로 누락한다. 보완을 거치지 못하거나 검토자가 중대한 문제가 있다고 판단해 반영에 실패하면 시험이 실패한다. 모델의 응답은 달라질 수 있다.

`target/trace.md`와 `target/trace.json`에서 요구사항마다 연결한 시험 ID와 위치, 실행 여부, 판정을 확인한다. 연결된 시험 중 하나라도 실패하면 해당 요구사항은 실패, 실패가 없고 미실행이 남으면 미실행이다. `target/live.json`에는 원문 위치·파일 해시와 네 사이클의 판본과 판정이 남는다. 매 실행은 이전 결과를 지운 뒤 시작한다. 전체 검증 시 한 ID라도 미연결·미실행·실패이면 성공으로 끝나지 않는다.

## 역할 실행

### Codex가 직접 수행하는 경우

`ORF_WORKER=codex`와 `ORF_CODEX`에 지정한 CLI를 사용한다. macOS에서 Codex CLI 0.147.0으로 검증했다. 웹 설정에서 Codex 구독에 연결한 뒤 시작한다. 연결을 해제하거나 제공자를 바꾸면 이 실행기는 일시정지한다. 서버를 다시 시작할 때도 같은 환경변수를 지정한다.

[Director](content/prompts/director.md)는 `agent context --summary`에서 `research_goal.md`와 현재 판단에 필요한 정보부터 읽는다. 연구자와 검토자에게는 [실행 지침](content/prompts/codex.md)에서 각자의 작업에 필요한 부분만 제공한다. `agent guide`로 [저장 형식](content/install.md#5-실행기와-연구자가-공유하는-구조)을 확인한다.

[설계 비교](spec/selection.md#sys-pick-075)를 켜면 Director는 `comparison.current`에서 주 과제를 읽는다. 마지막 주 비교가 같으면 요약에서 `comparison.last`를 생략한다. 두 항목을 모두 확인하려면 `show comparison`을 쓴다. 병행 조사의 검토가 끝나면 `updates`와 `agent updates`에서 해당 과제의 관측(`summary`)과 검토 결과(`comparison`)를 함께 읽는다. `recheck`가 있으면 원자료부터 다시 확인한다.

Director가 연구 기록 변경으로 거절된 뒤 `agent context --refresh`를 호출하면 [같은 실행에서 최신 판본을 확인](spec/selection.md#arc-pick-077)할 수 있다. 기존 전략 초안은 폐기되고 `slots`는 남은 자리만 센다. `--summary`는 현재 판단 기준을 읽기만 한다.

`orf show instructions 역할 --json`의 `launch`는 Codex가 지침을 읽기 위한 첫 명령이다. 실행 당시 `agent context`에서 `instructions.startup`, `instructions.common`, `instructions.extra`를 순서대로 읽는다. [편집](content/personal-ai.md#5-역할별-프롬프트)한 부분은 명령행 인자에 싣지 않는다. 검토할 때 `review_attempts`의 `code_commit`과 `result_commit`을 짝지어 확인한다. `changed`에는 같은 경로에서 내용이 달라지거나 삭제된 파일이 표시된다.

`orf show ID --review`로 과제나 문서의 최종 승인 보고를 확인한다. 문서는 `@판본`이나 `--at 커밋`으로 당시의 검토를 읽을 수 있다. HAI의 문서에서 같은 원문을 펼치거나 과제 이력에서 최종 검토로 이동한다.

다른 과제의 실험을 대조할 때 `orf list attempts --related T-번호`로 시도를 고른다. 실행 중인 연구자와 검토자는 `orf agent fetch A-번호`로 같은 연구실에 이미 제출한 코드와 결과 판본을 사본에 가져올 수 있다. `git show 판본:경로`로 열어 본다. 현재 작업과 검토 기준은 유지된다. [제출 여부와 결과 채택 여부](spec/cycle.md#sys-cycle-045)는 다르다.

- `codex exec --ephemeral`과 [Codex 권한 프로필](https://learn.chatgpt.com/docs/permissions)을 사용한다. 셸은 기본 도구와 과제 사본, ORF 실행 파일을 읽을 수 있다. 연구자만 과제 사본에 쓸 수 있다. 운영 키 대신 해당 실행 전용 인증을 전달한다.
- 웹 검색과 셸의 네트워크 접근을 허용한다. 외부 제공자와 공유할 수 있는 연구 자료만 사용한다. 외부 전송을 차단하는 환경이 필요한 연구실은 자체 역할 프로그램을 준비한다.
- 세 역할이 함께 쓸 도구는 `ORF_TOOLS`에, 연구자에게만 제공할 도구는 `ORF_RESEARCHER_TOOLS`에 서로 겹치지 않는 폴더를 지정한다. 둘 다 선택 사항이며 서버가 맡는 모든 연구실에 적용된다. 지정한 폴더는 해당 역할의 검색 경로와 읽기 권한에 추가된다. 키, 운영 DB나 연구실 원본은 넣지 않는다. 사용법은 역할별 추가 지침에 적는다.

### 별도 역할 프로그램을 연결하는 경우

1. `ORF_WORKER`에 실행 가능한 역할 프로그램의 절대 경로를 준다. 서버가 Director 전용 폴더 또는 과제별 사본에서 실행하고 `ORF_BIN`, `ORF_URL`, `ORF_LAB`와 현재 실행 전용 `ORF_TOKEN`을 넣는다. 신뢰하는 코드만 지정한다. 계정의 모든 파일 읽기와 네트워크 사용을 막는 보안 경계는 아니다.
2. `"$ORF_BIN" agent context --summary --json`으로 목적과 지침을 읽는다. `data.role`이 `director`이면 [배정 명령](content/prompts/director.md#배정-한-건마다-전략을-다시-판단한다)을 사용한다. 다른 역할은 `data.task.role`과 기준 커밋을 확인한다. 필요할 때 `show T-번호 --history`, `agent updates`, `agent guide`를 연다. 중단 후 기존 사본에는 미제출 변경이 남아 있을 수 있다. 새 기준과 작업 사본이 다르면 먼저 변경을 보존하고 기준 커밋을 통합한다.
3. 분석이 필요하면 `"$ORF_BIN" agent infer --file - --json`의 표준 입력에 질문과 필요한 자료만 준다. 서버가 연구 목적과 범위, 역할 지침과 추가 지침을 전달한다. 도구를 쓰는 에이전트의 시작 지침은 분석 모델에 보내지 않는다. 외부 제공자에게 보낼 수 있는 자료인지 확인한다. Codex는 [비대화 실행](https://learn.chatgpt.com/docs/non-interactive-mode)에서 읽기 전용·임시 세션을 사용하고 셸·앱·플러그인과 웹 검색을 끈다. 서명을 위한 키나 모델 계정 파일을 사본에 복사하지 않는다.
4. 중간 관측은 `agent observe`로 남긴다. 사람에게 답을 요청해 기다릴 때만 `agent report`로 끝낸다. 연구 성과와 조사 한계는 `agent submit`으로 검토에 넘긴다. [보고 형식](content/prompts/codex.md#researcher)에 따라 연구 문서를 참조한다. 가설 문서보다 나중에 반영된 직접 연구의 최종 보고는 해당 가설의 [현재 판단](spec/evidence.md#arc-evid-023)으로도 보인다.
5. 연구자는 `refs/orf/base`를 통합하고 `agent submit HEAD`로 현재 커밋을 제출한다. 검토자는 `agent revise --current` 또는 `agent approve --current`로 이번 실행에서 검토한 두 커밋에 판정한다. 전체 ID를 직접 지정해도 대조 기준은 같다. 서버가 최신 판본과 대상 제한을 다시 확인하고 로컬 Git에 반영한다. 사용자 CLI에 병합 권한은 없다.

연구자는 과제에 맞게 원문과 조사 범위를 정한다. 확인한 단서에만 `agent proposal <접수 ID> --use yes|no --reason <이유>`를 호출한다. 미검토 단서는 다음 실행에도 전달된다.

검토자는 `review_checks`의 실험마다 [검토 명령](content/prompts/codex.md#research-reviewer)의 `--alternative`에 다른 설명을, `--test`와 `--text`에 구별 방법과 관측을 담는다. 문헌 검토에는 `--alternative`를 쓰지 않는다.

재개할 때 `agent context --summary`의 `task.unfinished_attempts`에서 실험과 시도 ID를 확인한다. 같은 과제에서 같은 실험을 다시 시작하기 전에 실제 종료를 확인하고 해당 시도에 `finish`를 남긴다. 과제 제출 전에는 모든 시도의 종료를 확인한다.

첫 시도에서만 계획을 등록한다. 같은 ID로 재시도할 때는 `--code`와 `--input`을 다시 지정한다. 설계가 바뀌면 새 ID에 `--previous`로 원 실험을 연결한다. 실험은 `agent start <실험 ID> --gap <공백> --compare <비교> --control <대조군> --criterion <판정 기준> --code <코드 판본> --input <입력 판본>`으로 기록한다. 전용 자원이 필요할 때만 `--resource <이름>`을 덧붙인다. 같은 이름을 사용 중이면 기다린다. 종료를 확인하면 `agent finish <시도 ID> --outcome <분류> --log <로그> --result <결과>`로 보고한다.

별도로 계속 실행될 수 있는 도구는 과제의 CLI로 `agent execution <시도 ID> --state running`을 먼저 기록하고 성공한 뒤 실행한다. 해당 자원의 사용이 끝났음을 확인하면 같은 시도에 `--state ended`를 기록한다. 이때 다른 실험이 자원을 쓸 수 있다. 신호가 없는 도구는 결과 보고 때 자원을 반납한다. 같은 상태는 다시 보내도 된다. 연결이 끊기면 새로 시작하지 말고 같은 시도의 상태와 결과를 회수한다. 상태를 모르면 종료를 알리지 않는다. 도구가 시작을 기록했다면 종료 신호 전에는 `finish`가 거절된다. 두 신호는 같은 과제의 Researcher 권한을 쓴다. 장비에 직접 접속하거나 독립적으로 검증하는 기능은 실행 도구가 맡는다.

Codex는 [전역 지침](https://learn.chatgpt.com/docs/agent-configuration/agents-md)을 작업 폴더와 별도로 읽는다. ORF는 작업 폴더의 자동 지침을 끄고, 연결과 각 실행 전에 Codex 폴더에 `AGENTS.md` 또는 `AGENTS.override.md`가 있는지 확인한다. 파일이 있으면 새 실행을 보류하고 현황에 원인을 표시한다. 연구실에 필요한 안내는 [역할별 추가 지침](content/personal-ai.md)으로 설정한다.

기본 폴더는 서버 계정의 `~/.codex`다. 개인 지침이 있다면 작업 사본 밖의 전용 폴더를 지정한다. 아래는 최초 준비 예시다. 이미 연결한 전용 폴더라면 로그인 단계를 생략한다.

```sh
export ORF_CODEX_HOME="$HOME/.orf-codex"
mkdir -m 700 -p "$ORF_CODEX_HOME"
CODEX_HOME="$ORF_CODEX_HOME" codex login
CODEX_HOME="$ORF_CODEX_HOME" codex login status
```

서버를 시작할 때마다 같은 `ORF_CODEX_HOME`을 설정한다. 실환경 시험에서는 `CODEX_HOME="$ORF_CODEX_HOME" python3 tests/run.py --live`로 같은 프로필을 사용한다.

`ORF_INTERACTIVE_LOGIN=1`이면 로그인하지 않은 서버에서도 사용자가 웹에서 연결을 요청할 때 [공식 Codex 로그인](https://learn.chatgpt.com/docs/auth)을 서버 컴퓨터에서 시작할 수 있다. 기존 로그인 검증에서는 새 계정 인증을 수행하지 않는다.
