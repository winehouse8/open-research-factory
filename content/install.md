# 연구실 저장소 설치 지시서

연구실 운영자(PI)는 연구실의 최종 목적을 직접 쓴다. 무엇을 알아내고 싶은지, 왜 중요한지 자유롭게 적고 이 지시서와 함께 코딩 에이전트에게 건넨다. 이 문서는 실행기가 읽는 연구실 구조의 원본이다. 프레임워크 설치와 연구 실행은 별도 작업이다.

> 에이전트에게 보낼 말
>
> 내 계정에 새 비공개 연구실 저장소를 만들고 지정한 새 로컬 폴더에 초기화해 줘. 내가 쓴 연구 목적을 루트의 intent.md에 그대로 넣어 줘. 완료하면 원격 주소, 첫 커밋과 구조 검사 결과를 알려 줘. 연구는 시작하지 마.

## 1. 설치 대상 확인

이하 지시는 사용자가 새 연구실 설치를 요청했을 때만 수행한다.

- 사용자가 지정한 GitHub 소유자, 새 저장소 이름과 새 로컬 경로를 사용한다. 모르는 값은 한 번에 확인한다. 공개를 명시하지 않으면 비공개로 만든다.
- 기존 인증으로 GitHub 저장소 생성과 첫 푸시가 가능한지 확인한다. 인증 정보는 표시하거나 파일에 복사하지 않는다. 접근이 막히면 필요한 조치만 알려 준다.
- 원격의 같은 이름이나 이미 존재하는 로컬 경로에 덮어쓰지 않는다. 경로가 다른 Git 작업 트리 안에 있어도 중단한다. 이미 설치된 대상이라면 변경 없이 4절만 검사한다.
- 새 연구실에는 PI가 직접 쓴 원문과 아래 초기 구조만 넣는다. 목적이 비어 있거나 예시뿐이면 PI에게 원문을 요청한다. 연구 목적을 대신 작성하거나 요약하지 않는다.

### 상시 운영을 위한 연결

기본 구성은 실행기와 두 역할이 [같은 GitHub CLI 로그인](../spec/framework.md#arc-frame-017)을 쓰는 신뢰된 연구실이다. Git 작업 트리는 파일을 나누며 계정 권한을 격리하지 않는다.

- 실행할 계정에서 `gh`의 [브라우저 로그인과 HTTPS Git 인증](https://docs.github.com/en/github-cli/github-cli/authenticating-with-github-cli)을 준비한다. 자동 갱신을 쓰려면 로그인 유형과 실제 실행 환경의 인증 저장소 접근을 확인한다. 토큰을 에이전트별로 복사하지 않는다.
- 각 역할의 실행 환경에서 GitHub의 최신 `main`과 PR을 조회할 수 있는지 확인한다. 조회 확인과 실제 푸시·병합 성공은 구분한다.
- [GitHub의 필수 승인 규칙](https://docs.github.com/en/pull-requests/how-tos/review-pull-requests/approving-a-pull-request-with-required-reviews)을 확인한다. PR 작성 계정은 자기 PR을 승인할 수 없다. 별도 승인이 필요하면 무인 병합의 제약으로 알린다. 저장소 규칙을 임의로 변경하지 않는다.

## 2. 새 작업 공간 만들기

`git`과 GitHub CLI가 준비된 환경의 예시다. `OWNER`, `NAME`, `LAB_DIR`에 위에서 확인한 값을 사용한다. `LAB_DIR`은 부모 폴더가 존재하는 새 절대 경로다. `INTENT_FILE`은 PI가 제공한 Markdown 본문 파일의 절대 경로다. 이 예시는 본문 앞에 OKF 머리말만 붙인다. 오류가 나면 그 단계에서 멈춘다.

```sh
set -eu
: "${LAB_DIR:?}" "${OWNER:?}" "${NAME:?}" "${INTENT_FILE:?}"
case "$INTENT_FILE" in /*) ;; *) exit 1 ;; esac
test -f "$INTENT_FILE"
grep -q '[^[:space:]]' "$INTENT_FILE"
case "$LAB_DIR" in /*) ;; *) exit 1 ;; esac
parent=$(dirname "$LAB_DIR")
test -d "$parent"
if git -C "$parent" rev-parse --git-dir >/dev/null 2>&1; then exit 1; fi
mkdir "$LAB_DIR"
cd "$LAB_DIR"
git init -b main
mkdir -p research/questions research/hypotheses research/literature research/experiments research/cyclememory
cat > intent.md <<'INTENT'
---
type: "Intent"
title: "연구실의 최종 목적"
description: "연구실 운영자가 직접 작성한 연구 방향과 목적이다."
---
INTENT
cat "$INTENT_FILE" >> intent.md
cat > index.md <<'ROOT'
---
okf_version: "0.3"
title: "연구실"
description: "연구 질문에서 검토된 결과와 실행 이력까지 찾아간다."
---

# 연구실

- [연구실의 최종 목적](intent.md) — 운영자가 직접 쓴 원문
- [연구 색인](research/index.md) — 질문, 가설, 근거와 사이클을 찾는다.
ROOT
cat > research/index.md <<'RESEARCH'
# 연구

- [질문](questions/index.md) — 알아내려는 문제와 현재 답
- [가설](hypotheses/index.md) — 조건과 예측이 있는 명제
- [문헌](literature/index.md) — 원문에서 확인한 결과
- [실험](experiments/index.md) — 직접 수행한 비교와 실행 기록
- [사이클](cyclememory/index.md) — 실제 수행과 인계 순서
- [상대 순서](ranking.md) — 가설의 중요도와 신규성
RESEARCH
printf '# 연구 질문\n' > research/questions/index.md
printf '# 가설\n' > research/hypotheses/index.md
printf '# 문헌\n' > research/literature/index.md
printf '# 실험\n' > research/experiments/index.md
printf '# 사이클\n' > research/cyclememory/index.md
cat > research/ranking.md <<'RANK'
---
type: "Ranking"
title: "가설의 상대 순서"
description: "중요도와 신규성에서 각각 앞서는 가설부터 읽는다."
x-rf-importance: []
x-rf-novelty: []
---

# 가설의 상대 순서

머리말의 두 목록은 각각 1위부터 시작한다. [가설 색인](hypotheses/index.md)에서 원문을 찾는다.
RANK
git add -- intent.md index.md research/index.md research/ranking.md research/*/index.md
git diff --cached --check
git diff --cached --stat
```

## 3. 첫 게시

먼저 스테이징한 파일 아홉 개와 커밋 작성자 공개 범위를 확인한다. `intent.md` 본문이 PI의 원문과 일치하는지 확인한다. 개인 경로, 비밀값이나 가상 연구 결과가 보이면 게시하지 않는다. 새 저장소를 소유할 권한이 있는 대상에만 실행한다.

```sh
set -eu
cd "$LAB_DIR"
test "$(git diff --cached --name-only | wc -l)" -eq 9
git commit -m '연구실의 최종 목적과 지식 색인 준비'
gh repo create "$OWNER/$NAME" --private --source=. --remote=origin
git push -u origin main
```

공개 설치를 명시한 경우에만 생성 옵션을 `--public`으로 바꾼다. 생성이나 첫 푸시가 중단되면 남아 있는 로컬·원격 상태를 대조해 보고한다. 이미 존재하는 대상에 강제 푸시하거나 삭제하지 않는다.

## 4. 완료 확인

```sh
set -eu
cd "$LAB_DIR"
test "$(git rev-parse HEAD)" = "$(git ls-remote --exit-code origin refs/heads/main | cut -f1)"
gh repo view "$OWNER/$NAME" --json nameWithOwner,url,visibility,defaultBranchRef
git ls-tree -r --name-only HEAD
```

요청한 저장소, 원격 주소와 공개 범위, 기본 브랜치 `main`, 파일과 색인 링크가 모두 일치하는지 확인한다. 첫 설치에서는 아래 아홉 파일만 있어야 한다. 이후 검사에서는 사용자가 추가한 기록을 보존한다. GitHub에 접근하지 못했다면 로컬 준비와 원격 미확인을 구별해서 보고한다.

## 5. 실행기와 연구자가 공유하는 구조

```text
<연구실>/
├── intent.md
├── index.md
└── research/
    ├── index.md
    ├── ranking.md
    ├── questions/index.md
    ├── hypotheses/index.md
    ├── literature/index.md
    ├── experiments/index.md
    └── cyclememory/index.md
```

[운영자가 쓴 목적](../spec/mandate.md#sys-goal-019)의 원본은 각 연구실 GitHub 저장소의 `main` 루트에 있는 `intent.md` 하나다. 운영자는 [HAI에서 원문을 열고](../spec/hai.md#sys-hai-021) GitHub에서 수정한다. 변경이 `main`에 반영되면 다음 실행부터 새 원문을 읽는다.

기존 연구실에 이 문서가 없으면 PI가 직접 작성해 반영한 뒤 연구를 시작한다. 연구실 고유의 도구 사용법은 [역할별 추가 지침](../spec/framework.md#sys-frame-011)으로 설정한다.

### 연구가 시작된 뒤에만 추가할 파일

아래 경로에는 기존 연구실의 짧은 ID도 예시로 사용한다. 파일을 추가할 때는 해당 디렉터리 색인에 상대 링크와 한 줄 설명을 함께 적는다.

[새 기록 ID](../spec/records.md#arc-store-019)는 과제에서 정한다. 예를 들어 과제 `T-101`이 새 가설을 두 개 만들면 `H-101-1`, `H-101-2`를 사용한다. 과제 `T-102`가 처음 만든 가설은 `H-102-1`이다. 같은 기록의 보완은 ID를 유지하고 판본을 올린다. 이미 쓰는 ID는 재사용하지 않는다.

| 상대 경로 | 한 기록의 단위 |
|---|---|
| `research/questions/Q-001.md` | 질문의 범위, 바뀔 판단, 현재 답, 남은 공백과 변경 근거 |
| `research/hypotheses/H-001.md` | 질문 링크, 고정 명제, 대안, 반증 조건, 현재 판정과 판단 이력 |
| `research/literature/LIT-001.md` | 원문·판본·위치, 직접 확인한 범위, 결과와 한계 또는 조사 범위와 한정된 결론 |
| `research/experiments/EXP-001/experiment.md` | 고정 계획, 시도별 ID, 입력·코드 판본, 실제 관측과 해석, 로그 위치 |
| `research/cyclememory/C-001.md` | 과제와 연결된 한 사이클의 실행 순서, 각 보고, 인계 사유와 검토 기록 |
| `research/ranking.md` | 머리말의 두 목록에 모든 가설 ID를 각 순위대로 한 번씩 배치 |

실험 전용 코드가 있으면 해당 실험의 `code/`에 둔다. 대용량 자료는 접근 가능한 보관 위치와 판본만 기록한다. 인증이 담긴 주소는 쓰지 않는다. 완료 횟수는 완료된 사이클의 직접 대상에서 계산한다. 가설에 횟수나 순위 사본을 두지 않는다.

## 6. 실행기가 읽는 YAML 머리말

**본문에는 연구자가 논증을 쓰고, 머리말에는 실행기가 읽을 사실을 둔다.** 루트 색인은 OKF v0.3을 표시한다. 하위 색인에는 머리말을 두지 않는다. `x-rf-`는 [OKF §4.1](https://github.com/open-knowledge-format/open-knowledge-format/blob/main/SPEC.md)의 확장 키다.

연구 기록에는 `type`, `title`, `description`, 연구실 내 고유한 `x-rf-id`와 1부터 시작하는 정수 `x-rf-rev`를 둔다. 결과·해석·판정·연결이 바뀌면 판본을 올린다. 과거 판본은 Git에서 찾는다. 색인과 순위표는 위 설치 예시를 따른다.

| `type` | 기계가 읽을 추가 값 |
|---|---|
| `Question` | 가설이 없어도 된다. 연결된 가설은 가설 쪽에서 찾는다. |
| `Hypothesis` | `x-rf-questions`는 관련 질문 ID 한 개 이상의 목록이다. `x-rf-evidence`는 미판별·조건부 지지·근거 상충·반증 중 하나다. `x-rf-hold`는 추가 연구를 보류했을 때만 `true`, 그 외에는 `false`다. |
| `Literature` | `x-rf-results`에 개별 결과 ID를 중복 없이 나열한다. 검색 범위만 남길 때는 빈 목록을 쓴다. |
| `Experiment` | 실험 전체는 실험 ID로 참조한다. 개별 결과를 인용할 때는 `x-rf-results`에 결과 ID를 둔다. |
| `CycleMemory` | `x-rf-task`는 과제 ID, `x-rf-target`은 시작할 때 지정한 가설 ID다. 직접 대상이 없을 때만 명시적으로 `null`을 쓴다. 근거 변경으로 시작한 과제는 `x-rf-trigger`에 변경을 알린 원본의 ID와 새 판본을 둔다. |
| `Ranking` | `x-rf-importance`와 `x-rf-novelty`는 각 1위부터 시작하는 가설 ID 목록이다. 반증·보류된 가설도 순위를 유지한다. |

### 가설과 근거 연결

```yaml
---
type: Hypothesis
title: 같은 용량에서 반복 관측의 영향
description: 같은 표본의 중복을 표시하면 과신이 줄어든다는 예측이다.
x-rf-id: H-003
x-rf-rev: 2
x-rf-questions: [Q-001]
x-rf-evidence: 반증
x-rf-hold: false
x-rf-uses:
  - {ref: "LIT-001@2#R1", role: 반례}
  - {ref: "EXP-002@1", role: 전제}
---
```

- 현재 판단에 사용한 원본만 `x-rf-uses`에 적는다. `ref`는 `ID@판본`이며 개별 결과에는 `#결과ID`를 붙인다. 문헌 결과는 반드시 결과까지 지정한다. `role`은 전제·반례·원자료·발상 중 하나다. 원자료가 같으면 최초 관측으로 연결한다. 인용이 없으면 이 목록은 생략할 수 있다.
- 본문에서는 `[LIT-001@2#R1](../literature/LIT-001.md)`처럼 원본에 상대 링크를 걸고 해당 결과를 왜 사용했는지 쓴다. 예전 인용과 판정 이유는 이력에 남긴다. 역방향 목록은 따로 쓰지 않는다.
- 문헌이나 실험을 정정·철회·무효 처리한 판본에만 `x-rf-changes`를 둔다. `ref`에 영향을 받는 이전 판본과 결과를, `kind`에 정정·철회·무효 중 하나를 쓴다. 여러 판본이 영향을 받으면 각각 적는다. 전체 판본이 영향을 받으면 결과 ID를 생략한다.

예를 들어 `LIT-001`의 3판에서 2판의 결과 R1만 철회하면 다음과 같이 적는다. R2만 사용한 문서는 이 변경의 영향을 받지 않는다.

```yaml
x-rf-changes:
  - {ref: "LIT-001@2#R1", kind: 철회}
```

### 사이클의 실제 순서와 집계

```yaml
---
type: CycleMemory
title: 철회된 반례의 영향 확인
description: 가설의 기존 판단을 남은 독립 근거와 대조했다.
x-rf-id: C-014
x-rf-rev: 1
x-rf-task: T-018
x-rf-target: H-003
x-rf-trigger: "LIT-001@3"
---
```

- 같은 근거 변경이 한 가설에 여러 경로로 닿아도 `x-rf-trigger`와 `x-rf-target`이 같은 과제는 하나다. 다른 가설에는 각자 과제를 만든다. 검토 후 원격 `main`에 반영된 과제 ID마다 직접 대상에 한 번만 집계한다.
- 본문에는 관련 문서 링크를 둔다. 실행마다 순번, 실행 ID, 역할, 결과 보고 또는 중단 사실, 넘긴 이유를 실제 순서로 추가한다. 정해진 역할 순서나 횟수를 가정하지 않는다. 답을 기다린 단계와 재개 사유도 순서대로 남긴다. 개인 대화, 인증 정보, 모델의 비공개 추론이나 원시 통신 로그는 싣지 않는다.

필수 값 누락, 중복 ID, 없는 판본·결과, 잘못된 순위표는 [문서와 항목을 알려 고친다](../spec/records.md#sys-store-013). 누락된 직접 대상을 `null`로 간주하거나 본문에서 순위를 추측하지 않는다.

### 새 가설의 순위 근거

`research/ranking.md`에는 현재 순서만 둔다. Researcher의 비교 기록은 과제 보고에 넣어 해당 사이클 기록으로 이어지게 한다. 아래는 가상의 예다. 실제 비교에는 가설 원문과 근거 판본으로 가는 상대 링크를 쓴다.

```text
중요도 | H-003 > H-001 | H-003이 맞으면 적용할 수 있는 조건이 더 넓어진다.
신규성 | H-001 > H-003 | H-003의 예측 일부는 이미 LIT-002@1에 있다.
```

축마다 실제 비교한 쌍과 이유를 남긴다. 기존 가설이 없으면 두 목록에 첫 가설을 넣고 비교 상대가 없었음을 밝힌다.
