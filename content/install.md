# 연구실 저장소 설치 지시서

연구실 운영자(PI)는 연구 목표을 직접 쓴다. 무엇을 알아내고 싶은지, 왜 중요한지 자유롭게 적고 이 지시서와 함께 코딩 에이전트에게 건넨다. 이 문서는 실행기가 읽는 연구실 구조의 원본이다. 프레임워크 설치와 연구 실행은 별도 작업이다.

> 에이전트에게 보낼 말
>
> 연구실 서버에서 내가 지정한 새 폴더에 로컬 Git 저장소를 만들어 줘. 내가 쓴 연구 목적을 루트의 research_goal.md에 그대로 넣어 줘. 완료하면 저장소 절대 경로와 main의 첫 커밋, 구조 검사 결과를 알려 줘. 외부에 올리거나 연구를 시작하지 마.

## 1. 설치 대상 확인

이하 지시는 사용자가 새 연구실 설치를 요청했을 때만 수행한다.

- 연구실 서버의 새 절대 경로와 PI의 원문 파일을 확인한다. 상위 폴더가 있어야 한다. 다른 저장소 안에 만들거나 기존 폴더를 덮어쓰지 않는다. 이미 설치된 연구실이면 변경 없이 4절만 검사한다.
- 원문이 비어 있거나 예시뿐이면 PI에게 원문을 요청한다. 대신 작성하거나 요약하지 않는다.
- 서버에 Git과 로컬 커밋에 사용할 작성자 정보가 준비돼 있는지 확인한다. GitHub 계정과 원격 저장소는 필요 없다.

## 2. 새 저장소 만들기

`LAB_DIR`은 만들 폴더의 절대 경로다. `RESEARCH_GOAL_FILE`은 PI가 제공한 Markdown 본문 파일의 절대 경로다. 본문 앞에 OKF 머리말만 붙인다. 세 명령 묶음은 각각 별도 셸에서 같은 환경변수로 실행한다. 오류가 나면 그 단계에서 멈춘다.


```sh
set -eu
: "${LAB_DIR:?}" "${RESEARCH_GOAL_FILE:?}"
test -z "${GIT_DIR-}${GIT_WORK_TREE-}${GIT_INDEX_FILE-}"
umask 077
case "$RESEARCH_GOAL_FILE" in /*) ;; *) exit 1 ;; esac
test -f "$RESEARCH_GOAL_FILE"
grep -q '[^[:space:]]' "$RESEARCH_GOAL_FILE"
case "$LAB_DIR" in /*) ;; *) exit 1 ;; esac
parent=$(dirname "$LAB_DIR")
test -d "$parent"
if git -C "$parent" rev-parse --git-dir >/dev/null 2>&1; then exit 1; fi
mkdir "$LAB_DIR"
cd "$LAB_DIR"
git init -b main
mkdir -p research/questions research/hypotheses research/literature research/experiments
cat > research_goal.md <<'GOAL'
---
type: "Intent"
title: "연구 목표"
description: "연구실 운영자가 직접 작성한 연구 방향과 목적이다."
---
GOAL
cat "$RESEARCH_GOAL_FILE" >> research_goal.md
cat > index.md <<'ROOT'
---
okf_version: "0.3"
title: "연구실"
description: "연구 질문에서 가설과 검토된 근거까지 찾아간다."
---

# 연구실

- [연구 목표](research_goal.md) — 운영자가 직접 쓴 원문
- [연구 색인](research/index.md) — 질문, 가설과 근거를 찾는다.
ROOT
cat > research/index.md <<'RESEARCH'
# 연구

- [질문](questions/index.md) — 알아내려는 문제와 현재 답
- [가설](hypotheses/index.md) — 조건과 예측이 있는 명제
- [문헌](literature/index.md) — 원문에서 확인한 결과
- [실험](experiments/index.md) — 직접 수행한 비교와 실행 기록
RESEARCH
printf '# 연구 질문\n' > research/questions/index.md
printf '# 가설\n' > research/hypotheses/index.md
printf '# 문헌\n' > research/literature/index.md
printf '# 실험\n' > research/experiments/index.md
git add -- research_goal.md index.md research/index.md research/*/index.md
git diff --cached --check
git diff --cached --stat
```

## 3. 첫 커밋

스테이징한 일곱 파일과 작성자 정보를 확인한다. `research_goal.md`의 본문이 원문과 일치하는지 살핀다. 비밀값이나 가상 연구 결과가 보이면 멈춘다.

```sh
set -eu
test -z "${GIT_DIR-}${GIT_WORK_TREE-}${GIT_INDEX_FILE-}"
cd "${LAB_DIR:?}"
test "$(git rev-parse --show-toplevel)" = "$(pwd -P)"
test "$(git symbolic-ref HEAD)" = refs/heads/main
if git rev-parse --verify HEAD >/dev/null 2>&1; then exit 1; fi
test "$(git diff --cached --name-only | wc -l)" -eq 7
git commit -m '연구 목표와 지식 색인 준비'
```

## 4. 완료 확인

```sh
set -eu
test -z "${GIT_DIR-}${GIT_WORK_TREE-}${GIT_INDEX_FILE-}"
cd "${LAB_DIR:?}"
root=$(git rev-parse --show-toplevel)
test "$root" = "$(pwd -P)"
revision=$(git rev-parse --verify 'refs/heads/main^{commit}')
printf '서버 저장소 · main · %s\n' "$root"
printf '기준 커밋 · %s\n' "$revision"
git ls-tree -r --name-only "$revision"
```

출력한 절대 경로가 [HAI에 표시할 저장소 루트](../spec/hai.md#sys-hai-024)다. `main`은 브랜치 이름이다. 파일 목록과 색인 링크를 확인한다. 처음에는 아래 일곱 파일만 있어야 한다. 기존 연구실은 추가 기록을 보존한다.


## 이전 버전에서 이름을 바꿀 때

새로 설치하면 이 단계는 건너뛴다. 기존 연구실은 일시정지하고 실행이 끝나면 백업한다. 로컬 `main`에서 `git mv intent.md research_goal.md`로 파일 이름만 바꾼다. 루트 `index.md`의 링크도 바꿔 함께 커밋한다. OKF의 `type: "Intent"`와 PI가 쓴 본문은 유지한다. 직접 추가한 지침에 예전 경로가 있으면 고친다. 새 버전에서 `orf show research-goal`로 원문을 대조한 뒤 재개한다.

<!-- orf:records -->
## 5. 실행기와 연구자가 공유하는 구조

```text
<연구실>/
├── research_goal.md
├── index.md
└── research/
    ├── index.md
    ├── questions/index.md
    ├── hypotheses/index.md
    ├── literature/index.md
    └── experiments/index.md
```

[운영자가 쓴 목적](../spec/mandate.md#sys-goal-019)의 원본은 연구실 로컬 Git `main` 루트의 `research_goal.md` 하나다. PI는 [HAI에서 원문과 위치를 확인](../spec/hai.md#sys-hai-025)하고 서버에서 원문을 수정해 `main`에 커밋한다. 다음 실행부터 새 원문을 읽는다.

연구 자동 병합 범위는 `research/` 아래의 연구 기록이다. 루트 `research_goal.md`와 `index.md`는 운영자가 관리한다. `research_goal.md`가 없으면 PI가 직접 작성해 반영한 뒤 연구를 시작한다. 연구실 고유의 도구 사용법은 [역할별 추가 지침](../spec/framework.md#sys-frame-011)으로 설정한다.

### 연구가 시작된 뒤에만 추가할 파일

아래 경로에는 기존 연구실의 짧은 ID도 예시로 사용한다. 파일을 추가할 때는 해당 디렉터리 색인에 상대 링크와 한 줄 설명을 함께 적는다.

[새 기록 ID](../spec/records.md#arc-store-019)는 과제에서 정한다. 예를 들어 과제 `T-101`이 새 가설을 두 개 만들면 `H-101-1`, `H-101-2`를 사용한다. 과제 `T-102`가 처음 만든 가설은 `H-102-1`이다. 같은 기록의 보완은 ID를 유지하고 판본을 올린다. 이미 쓰는 ID는 재사용하지 않는다.

| 상대 경로 | 한 기록의 단위 |
|---|---|
| `research/questions/Q-001.md` | 질문의 범위, 바뀔 판단, 현재 답, 남은 공백과 변경 근거 |
| `research/hypotheses/H-001.md` | 질문 링크, 고정 명제, 대안, 반증 조건, 현재 판정과 판단 이력 |
| `research/literature/LIT-001.md` | 원문·판본·위치, 직접 확인한 범위, 결과와 한계 또는 조사 범위와 한정된 결론 |
| `research/experiments/EXP-001/experiment.md` | 고정 계획, 시도별 ID, 입력·코드 판본, 실제 관측과 해석, 로그 위치 |

실험 전용 코드는 해당 실험의 `code/`에 둔다. 결과 CSV는 `experiment.md` 옆에 UTF-8 일반 파일로 두고 본문에서 연결한다. 예를 들어 `[관측값](results.csv)`로 연결하고 시도 로그에도 실제 위치를 적는다. 기존 실험의 `code/` 아래에 남아 있는 CSV도 판본 검사에 포함한다. CSV를 추가하거나 바꿀 때는 같은 실험의 `experiment.md`도 함께 제출한다. 이미 반영된 실험은 판본을 올린다. 대용량 자료는 접근 가능한 보관 위치와 판본만 기록한다. 인증이 담긴 주소는 쓰지 않는다. 가설에 완료 횟수 사본을 두지 않는다.

새 문서는 해당 종류의 `index.md` 끝에 `- [LIT-1-1](LIT-1-1.md) — 한 줄 설명`처럼 한 줄씩 추가한다. 실험은 `- [EXP-1-1](EXP-1-1/experiment.md) — 한 줄 설명`으로 연결한다. 병렬 작업의 독립적인 추가분은 검토 전에 자동으로 합친다. 제출할 때 설명이 충돌하면 안내받은 최신 `main` 판본과 대조해 같은 실행에서 해결하고 다시 제출한다.

## 6. 실행기가 읽는 YAML 머리말

**본문에는 연구자가 논증을 쓰고, 머리말에는 실행기가 읽을 사실을 둔다.** 루트 색인은 OKF v0.3을 표시한다. 하위 색인에는 머리말을 두지 않는다. `x-rf-`는 [OKF §4.1](https://github.com/open-knowledge-format/open-knowledge-format/blob/main/SPEC.md)의 확장 키다.

[기록 사용 여부](../spec/records.md#arc-store-021)는 연구실 설정에서 확인한다. 문서에 복사하지 않는다.

색인에서 관련 기록을 고른 뒤 `description`만 읽어도 무엇을 비교했고 무엇이 아직 불확실한지 알 수 있게 쓴다. 선행연구는 제목이나 설명에 원 논문·코드 이름 등 검색할 단서를 남긴다. 상세한 조건과 판단 이유는 본문에 쓴다.

HAI는 검토된 `title`과 `description`을 그대로 보여 준다. [작성과 검토 기준](../spec/hai.md#sys-hai-028)에 따라 무엇을 알아내려는지 먼저 쓰고, 전문적인 논증은 본문에서 이어 간다.

연구 기록에는 `type`, `title`, `description`, 연구실 내 고유한 `x-rf-id`와 1부터 시작하는 정수 `x-rf-rev`를 둔다. 판본은 검토를 거쳐 `main`에 반영된 기록을 기준으로 센다. 처음 제출하는 문서는 보완을 거듭해도 1판이다. 이 문서를 인용할 때도 1판을 쓰고 초안 간 차이는 정정으로 기록하지 않는다. 기존 문서를 수정하면 `main`에 있는 판본보다 높인다. 색인은 위 설치 예시를 따른다.

| `type` | 기계가 읽을 추가 값 |
|---|---|
| `Question` | 검토할 답과 남은 의문은 각각 `x-rf-answer`와 `x-rf-open`에 한 문장씩 쓴다. 아직 확인한 답이 없으면 답은 생략한다. 답의 근거는 가설이 없어도 `x-rf-uses`에 적는다. 관련 가설 목록은 가설 쪽에서 찾는다. |
| `Hypothesis` | `x-rf-assessment`에는 근거로 판단할 수 있는 범위와 남은 한계를 한 문단으로 쓴다. `x-rf-questions`는 관련 질문 ID 한 개 이상의 목록이다. `x-rf-evidence`는 미판별·조건부 지지·근거 상충·반증 중 하나다. `x-rf-hold`는 추가 연구를 보류했을 때만 `true`, 그 외에는 `false`다. |
| `Literature` | `x-rf-results`에 개별 결과 ID를 중복 없이 나열한다. 검색 범위만 남길 때는 빈 목록을 쓴다. |
| `Experiment` | 실험 전체는 실험 ID로 참조한다. 개별 결과를 인용할 때는 `x-rf-results`에 결과 ID를 둔다. |

### 질문·가설과 근거 연결

```yaml
---
type: Hypothesis
title: 같은 용량에서 반복 관측의 영향
description: 같은 표본의 중복을 표시하면 과신이 줄어든다는 예측이다.
x-rf-id: H-003
x-rf-rev: 2
x-rf-questions: [Q-001]
x-rf-evidence: 반증
x-rf-assessment: 중복을 표시해도 과신이 줄지 않았다. 다른 측정 조건은 확인하지 않았다.
x-rf-hold: false
x-rf-uses:
  - {ref: "LIT-001@2#R1", role: 반례, argument: 1}
  - {ref: "EXP-002@1", role: 전제, argument: 1}
---
```

- 가설에서는 전제·반례·원자료마다 1 이상의 정수 `argument`를 적는다. 함께 쓰는 근거에 같은 번호를 붙인다. 서로 독립적인 설명이면 다른 번호를 쓴다. 본문에서 논증 번호별로 어떤 조건에서 관측이 예측으로 이어지는지 설명한다. 예측은 그대로 두고 새로운 설명을 더할 수 있다. 질문과 발상의 출처에는 번호가 필요 없다.
### 연구 기록의 연결

질문·가설·선행연구·실험 모두 같은 규칙을 쓴다. 가설이 답하는 질문은 `x-rf-questions`에 둔다. 어떤 결론에서 다른 기록의 특정 결과를 사용했다면 **쓴 쪽**에만 다음처럼 적는다.

```yaml
x-rf-uses:
  - {ref: "LIT-001@2#R1", role: 반례}
x-rf-causal:
  - {cause: "예시를 두 번 보여 준다", effect: "처음 보는 문제의 오답이 줄어든다"}
```

위 예시는 질문에서 선행연구를 반례로 인용한 경우다. `x-rf-causal`은 원인과 결과의 방향 자체를 연구할 때만 쓴다. 원인과 예상 결과를 실제 조건으로 쓴다. 논문이 효과를 입증했다는 의미가 아니다. 문헌이나 실험의 특정 결과에 한정하려면 같은 항목에 `result: R1`처럼 이 문서의 결과 ID를 붙인다. 단순 비교나 상관관계라면 생략한다.

- 현재 판단에 사용한 원본만 `x-rf-uses`에 적는다. `ref`는 `ID@판본`이며 개별 결과에는 `#결과ID`를 붙인다. 문헌 결과는 반드시 결과까지 지정한다. `role`은 전제·반례·원자료·발상 중 하나다. 원자료가 같으면 최초 관측으로 연결한다. 인용이 없으면 이 목록은 생략할 수 있다.
- 본문에서는 `[LIT-001@2#R1](../literature/LIT-001.md)`처럼 원본에 상대 링크를 걸고 해당 결과를 왜 사용했는지 쓴다. 예전 인용과 판정 이유는 이력에 남긴다. 역방향 목록은 따로 쓰지 않는다.

### 실험 시도

- 실험별로 이번 제출 전 마지막으로 측정한 시도 ID(예: `A-2`)를 `x-rf-results`에 포함한다. `orf list attempts`의 `code_commit`은 시작 당시 작업 사본, `result_commit`은 측정을 마칠 때의 결과표, `submission`은 해당 시도 이후 처음 등록한 제출본이다. 외부 코드와 입력은 `--code`, `--input`에 재현 가능한 판본을 적는다.
- `task_merge`는 원래 과제가 병합된 커밋이다. 아직 병합되지 않았으면 `null`이다. `listed_in_main`은 조회한 `main` 판본에서 원 실험 문서의 `x-rf-results`에 해당 시도 ID가 있는지다. 목록을 확인할 수 없으면 `null`이다. 시도별 결론은 [검토된 기록](../spec/cycle.md#sys-cycle-042)에서 확인한다.
- 보완 시 다시 실행하지 않고 결과표만 바꾸면 `study.reanalysis`에 실험 ID별 원자료와 이유를 남긴다.

- 실행 시도와 문서 판본을 구분한다. 초안에서 여러 번 실행해도 첫 제출은 1판이다. `#결과ID`는 해당 판본의 `x-rf-results`에 있어야 한다. 실패 기록은 보존하되 그 시도에서 얻지 못한 측정값을 인용하지 않는다.

### 근거의 정정과 철회

- 문헌이나 실험을 정정·철회·무효 처리한 판본에만 `x-rf-changes`를 둔다. `ref`에 영향을 받는 이전 판본과 결과를, `kind`에 정정·철회·무효 중 하나를 쓴다. 여러 판본이 영향을 받으면 각각 적는다. 전체 판본이 영향을 받으면 결과 ID를 생략한다.

예를 들어 질문의 답이 문헌 결과에만 의존하면 질문 머리말의 `x-rf-uses`에 `{ref: "LIT-001@2#R1", role: 전제}`를 목록 항목으로 적는다. 해당 가설이 없어도 [답을 다시 확인할 과제](../spec/evidence.md#arc-evid-016)를 찾을 수 있다.

`LIT-001`의 3판에서 2판의 결과 R1만 철회하면 다음과 같이 적는다. R2만 사용한 문서는 이 변경의 영향을 받지 않는다.

```yaml
x-rf-changes:
  - {ref: "LIT-001@2#R1", kind: 철회}
```

필수 값 누락, 중복 ID, 없는 판본·결과는 [문서와 항목을 알려 고친다](../spec/records.md#sys-store-013).

## 7. 과제 이력과 연구 문서

[DB의 과제 이력](../spec/cycle.md#arc-cycle-037)은 첫 실행부터 보완, 마지막 검토 의견, 반영 확인까지 기록한다. 과제 ID로 조회한다. 연구 문서에는 다음 연구자가 판단을 재검토하는 데 필요한 근거와 원문 링크를 남긴다. 개인 대화, 인증 정보, 비공개 추론과 원시 통신 로그는 기록하지 않는다.

가설별 횟수는 [완료한 과제](../spec/cycle.md#sys-cycle-012)에서 계산한다. Git만 복원하면 실행 이력과 횟수를 복구할 수 없다. 백업하거나 옮길 때는 쓰기가 멈춘 같은 시점의 Git 저장소 전체, 운영 DB와 진행 중인 작업 사본을 함께 보존한다. 외부 사본은 자동 동기화되지 않는다.

운영 시 두 연구 역할은 [과제별 사본](../spec/cycle.md#arc-cycle-032)에서 일한다. [기준 저장소와 DB에 직접 쓰지 못하도록](../spec/framework.md#arc-frame-020) 실행 환경을 분리한다. 위 명령은 저장소만 초기화한다.
