# Open Research Factory

Open Research Factory는 AI와 함께 가설을 세우고 실험을 검토하는 오픈소스 프레임워크입니다. 각 연구실이 검토한 근거를 쌓아 다음 연구에 활용하도록 설계합니다.

**모델 없이 연구 두 사이클을 재현하거나, 별도 시험에서 실제 모델로 공개 논문을 비교할 수 있습니다.** 웹과 CLI는 같은 Rust 서버를 사용합니다. 진행 중인 과제와 설정은 SQLite에, 검토를 통과한 연구는 로컬 Git에 남습니다.

Director가 이전 과제에서 무엇을 알아냈고 무엇이 여전히 불분명한지 확인한 뒤 다음 연구를 제안합니다. Researcher는 조사와 실험 방법을 고릅니다. 한 명의 Research Reviewer가 반론과 근거를 독립적으로 검토하고, 필요한 보완을 거친 판본만 실행기가 병합합니다.

[프레임워크 설계 철학](FRAMEWORK_PHILOSOPHY.md)에서 설계 원칙을, [시스템 명세](spec/index.md)에서 구체적인 동작과 책임을 확인할 수 있습니다.

## 빠른 시작

이 코드가 있는 Git 작업본의 루트에서 실행하세요. 검증 환경은 Apple Silicon Mac, Xcode 명령줄 도구의 Git 2.50.1과 Python 3.9.6, Rust 1.101.0입니다. Cargo와 Rust 2024 지원, `git merge-tree --write-tree`, `/usr/bin/python3`, `/usr/bin/sandbox-exec`가 필요합니다. 역할 실행은 현재 macOS에서만 지원합니다.

```sh
cargo build --locked
python3 tests/demo.py
```

터미널에 표시된 로컬 주소를 열고 시연용 읽기 키를 입력하세요. 가설 H-001의 완료 횟수가 **2회**이고 첫 과제에 **보완 요청 → 재제출 → 승인 → 반영 확인**이 보이면 성공입니다. 두 번째 과제는 첫 과제에서 중복을 제거한 평균 5를 이용해 대조군 확대를 선택합니다. 종료하려면 Ctrl+C를 누르세요. 시연용 임시 연구실은 지워집니다.

## 회귀시험

기반과 모의 연구만 실행하려면 `python3 tests/run.py A B`를 사용하세요. 웹까지 시험하려면 Node.js와 Chrome, Playwright Core가 필요합니다. 아래 예시는 프로젝트 안에 시험 도구를 설치합니다.

```sh
npm install --prefix target/browser playwright-core@1.62.1
export ORF_PLAYWRIGHT="$PWD/target/browser/node_modules/playwright-core"
export ORF_CHROME="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
python3 tests/run.py
```

기본 시험은 구독을 사용하지 않습니다. [전체 시험 실행법](DEVELOPMENT.md#전체-요구사항-검증)에 따라 `--live`를 명시하면 실제 구독과 로컬 모델로도 검증합니다.

첫 빌드 때 의존성을 내려받습니다. 이후에는 `CARGO_NET_OFFLINE=true python3 tests/run.py`로 실행할 수 있습니다. `python3 tests/run.py A`로 기반만, `python3 tests/run.py 2.10`으로 한 사례만 확인할 수 있습니다. 실행할 때마다 `target/trace.md`와 `target/trace.json`을 새로 씁니다. 일부 시험만 실행하면 나머지는 미실행으로 남습니다. [개발 기록](DEVELOPMENT.md)에 단계별 범위와 한계가 있습니다.

## 새 연구실 준비

먼저 연구실 운영자가 **무엇을 알아내고 싶은지, 왜 중요한지** 직접 적어 주세요. 코딩 에이전트에게 원문과 [설치 지시서](content/install.md), 연구실 서버의 새 폴더 경로를 알려 주세요. 운영자의 글은 연구실 루트의 `research_goal.md`에 들어갑니다.

연구실의 기준은 **서버의 로컬 Git `main`**입니다. GitHub 계정이나 원격 저장소는 필요 없습니다. [HAI 명세](spec/hai.md#sys-hai-024)에는 첫 화면에서 이 저장소의 경로를 확인하는 방법이 있습니다. 실제 연구 목적, 연구 데이터와 인증 정보는 이 공개 프로젝트에 넣지 마세요.

- [제품 구성](spec/framework.md)에서 개발할 디렉터리와 시스템의 역할을 확인하세요.
- [개인 AI 운영 매뉴얼](content/personal-ai.md)에서 CLI로 자료를 제안하거나 잘못 입력한 내용을 고치고 연구실을 운영하는 방법을 확인하세요.
- [Research Reviewer 지침](content/prompts/research-reviewer.md)에서 근거와 저장소를 검토하는 기준을 확인하세요.
- HAI 설정에서 [역할별 프롬프트](content/personal-ai.md#5-역할별-프롬프트)를 읽거나 수정하세요. 변경은 다음 실행에 적용됩니다.
- [Researcher 지침](content/prompts/researcher.md)에서 조사·재분석·실험을 고르는 방법을 확인하세요.

이 버전은 새 연구실에서 시작합니다. 이전 버전의 운영 DB와 연구 저장소는 별도로 보존하세요.

## 직접 만든 연구실 열기

설치 지시서대로 준비한 별도의 실습용 Git 작업본을 지정하세요. 운영 키는 직접 정하고 상태 폴더는 Git 밖에 둡니다. 다음은 macOS 기본 셸에서 실행하는 예입니다.

```sh
read -rs ORF_TOKEN
export ORF_TOKEN
target/debug/orf serve --state /절대경로/운영상태 demo=/절대경로/연구실
```

서버가 출력한 주소로 접속하세요. 별도 터미널에서 다음 예시의 주소를 실제 주소로 바꾸고 같은 키를 입력하면 CLI로 조회할 수 있습니다.

```sh
read -rs ORF_TOKEN
export ORF_TOKEN
export ORF_URL=http://127.0.0.1:포트
target/debug/orf --lab demo status --json
target/debug/orf --lab demo show assignments
target/debug/orf --lab demo show selection
target/debug/orf --help
```

`ORF_READER`를 서버에 별도로 설정하면 그 키로는 조회만 할 수 있습니다. 서버는 이 컴퓨터에서만 접속할 수 있습니다. 첫 실행 시 일시정지로 열리며, 다시 열 때 같은 연구실 이름·경로와 상태 폴더를 사용하세요. `ORF_WORKER`로 역할 프로그램을 지정하지 않은 경우 CLI·API와 웹으로 관리·조회할 수 있습니다. 세 역할이 자동 인계되는 예는 위의 시연을 이용하세요.

## 모델 연결

서버를 시작하기 전에 제공자를 준비하세요. Codex 구독을 쓸 때는 공식 CLI에 로그인하고 `ORF_CODEX`에 실행 파일의 절대 경로를 설정합니다. 로컬 모델은 OpenAI 호환 API를 이 컴퓨터에서 열고 별칭을 `orf`로 정해 `ORF_MODEL_API=http://127.0.0.1:포트`를 지정합니다. 웹에서 운영자 키로 로그인한 다음 **설정 → 연구 모델**에서 하나를 연결합니다. 다음 역할 실행부터 적용됩니다.

Codex가 연구 선택과 수행, 검토를 직접 맡으려면 로그인한 Mac에서 서버를 시작하기 전에 다음 두 변수를 설정하세요.

```sh
export ORF_WORKER=codex
export ORF_CODEX="$(command -v codex)"
```

개인 Codex 폴더에 `AGENTS.md`나 `AGENTS.override.md`가 있다면 [연구용 프로필](DEVELOPMENT.md#역할-실행)을 따로 지정하세요. 개인 지침 파일이 있는 프로필에서는 새 연구를 시작하지 않습니다.

웹에서 Codex를 연결하고 연구를 시작하면 구독 사용량이 발생합니다. 연구자가 직접 검색하고 공개 원문을 열어 무엇을 얼마나 읽을지 결정합니다. 과제별로 별도 세션을 열고 검토자는 제출된 사본을 읽기 전용으로 검토합니다. [역할 실행 안내](DEVELOPMENT.md#역할-실행)에서 도구 연결과 별도 역할 프로그램 사용법을 확인하세요.

## 지금 살펴볼 내용

- [명세 작성 원칙](spec/spec%20rule.md)에서 요구사항 작성과 시험 결과 추적의 기준을 확인하세요.
- [결정 이력](spec/spec%20rule_meta.tsv)에서 각 규칙을 정한 이유와 연구 책임자(PI)의 실제 발언을 읽을 수 있습니다.
- [명세 색인](spec/index.md)에서 관심 있는 주제를 찾으세요.

## 참여하기

모호한 규칙이나 빠진 사용 사례가 있으면 [이슈](https://github.com/winehouse8/open-research-factory/issues)에 **관련 ID, 어떤 상황인지, 기대하는 결과**를 적어 주세요. 수정안은 풀 리퀘스트로 제안할 수 있습니다.

공개 예시에는 가상 데이터를 사용하세요. 연구실별 비공개 자료와 인증 정보는 각자의 환경에 보관하세요.

## 라이선스

이 프로젝트의 명세와 코드는 [MIT 라이선스](LICENSE)를 따릅니다.
