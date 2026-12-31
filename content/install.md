# 연구실 저장소 설치 지시서

이 문서 하나를 코딩 에이전트에게 건네면 새 GitHub 연구실을 준비할 수 있다. 이 문서는 실행기가 읽는 연구실 구조의 원본이다. 프레임워크 설치와 연구 실행은 별도 작업이다.

> 에이전트에게 보낼 말
>
> 이 문서에 따라 내 계정에 새 비공개 연구실 저장소를 만들고 지정한 새 로컬 폴더에 초기화해 줘. 완료하면 원격 주소, 첫 커밋과 구조 검사 결과를 알려 줘. 연구는 시작하지 마.

## 1. 설치 대상 확인

이하 지시는 사용자가 새 연구실 설치를 요청했을 때만 수행한다.

- 사용자가 지정한 GitHub 소유자, 새 저장소 이름과 새 로컬 경로를 사용한다. 모르는 값은 한 번에 확인한다. 공개를 명시하지 않으면 비공개로 만든다.
- 기존 인증으로 GitHub 저장소 생성과 첫 푸시가 가능한지 확인한다. 인증 정보는 표시하거나 파일에 복사하지 않는다. 접근이 막히면 필요한 조치만 알려 준다.
- 원격의 같은 이름이나 이미 존재하는 로컬 경로에 덮어쓰지 않는다. 경로가 다른 Git 작업 트리 안에 있어도 중단한다. 이미 설치된 대상이라면 변경 없이 4절만 검사한다.
- 기존 저장소의 이력과 데이터를 복사하지 않는다. 아래의 빈 구조만 만든다. 문서에 없는 다른 파일이나 연구 자료는 포함하지 않는다.

## 2. 새 작업 공간 만들기

`git`과 GitHub CLI가 준비된 환경의 예시다. `OWNER`, `NAME`, `LAB_DIR`에 위에서 확인한 값을 사용한다. `LAB_DIR`은 부모 폴더가 존재하는 새 절대 경로다. 오류가 나면 그 단계에서 멈춘다.

```sh
set -eu
: "${LAB_DIR:?}" "${OWNER:?}" "${NAME:?}"
case "$LAB_DIR" in /*) ;; *) exit 1 ;; esac
parent=$(dirname "$LAB_DIR")
test -d "$parent"
if git -C "$parent" rev-parse --git-dir >/dev/null 2>&1; then exit 1; fi
mkdir "$LAB_DIR"
cd "$LAB_DIR"
git init -b main
mkdir -p research/questions research/hypotheses research/literature research/experiments research/cyclememory
cat > index.md <<'ROOT'
---
okf_version: "0.3"
title: "연구실"
description: "연구 질문에서 검토된 결과와 실행 이력까지 찾아간다."
---

# 연구실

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
---

# 가설의 상대 순서

## 중요도

## 신규성
RANK
git add -- index.md research/index.md research/ranking.md research/*/index.md
git diff --cached --check
git diff --cached --stat
```

## 3. 첫 게시

먼저 스테이징한 파일 여덟 개와 커밋 작성자 공개 범위를 확인한다. 개인 경로, 비밀값이나 가상 연구 결과가 보이면 게시하지 않는다. 새 저장소를 소유할 권한이 있는 대상에만 실행한다.

```sh
set -eu
cd "$LAB_DIR"
test "$(git diff --cached --name-only | wc -l)" -eq 8
git commit -m '빈 연구실과 지식 색인 준비'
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

요청한 저장소, 원격 주소와 공개 범위, 기본 브랜치 `main`, 파일과 색인 링크가 모두 일치하는지 확인한다. 첫 설치에서는 아래 여덟 파일만 있어야 한다. 이후 검사에서는 사용자가 추가한 기록을 보존한다. GitHub에 접근하지 못했다면 로컬 준비와 원격 미확인을 구별해서 보고한다.

## 5. 실행기와 연구자가 공유하는 구조

```text
<연구실>/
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

연구실마다 같은 구조를 사용한다. `intent.md`는 원하는 사용자가 루트에 추가할 수 있다. 없을 때도 PI가 [연구실 설정](../spec/mandate.md#sys-goal-017)에서 방향을 정할 수 있도록 설계한다. 공통 지침과 실행기 코드는 프레임워크에서 관리한다. 연구실 고유의 도구 사용법은 [역할별 추가 지침](../spec/framework.md#sys-frame-011)으로 설정한다. 이 설정은 저장소 초기화에 필요하지 않다.

### 연구가 시작된 뒤에만 추가할 파일

아래 식별자와 경로는 예시다. 기존 연구실에 파일을 추가할 때는 해당 디렉터리 색인에 상대 링크와 한 줄 설명을 함께 적는다. 새 번호를 배정하기 전에 진행 중인 변경과 최신 원격 기록에서 중복을 확인한다.

| 상대 경로 | 한 기록의 단위 |
|---|---|
| `research/questions/Q-001.md` | 질문의 범위, 바뀔 판단, 현재 답, 남은 공백과 변경 근거 |
| `research/hypotheses/H-001.md` | 질문 링크, 고정 명제, 대안, 반증 조건, 현재 판정과 판단 이력 |
| `research/literature/LIT-001.md` | 원문·판본·위치, 직접 확인한 범위, 결과와 한계 또는 조사 범위와 한정된 결론 |
| `research/experiments/EXP-001/experiment.md` | 고정 계획, 시도별 ID, 입력·코드 판본, 실제 관측과 해석, 로그 위치 |
| `research/cyclememory/C-001.md` | 과제와 연결된 한 사이클의 실행 순서, 각 보고, 인계 사유와 검토 기록 |
| `research/ranking.md` | 두 제목 아래에 각 가설로 가는 상대 링크를 앞선 순서대로 배치 |

실험 전용 코드가 있으면 해당 실험의 `code/`에 둔다. 대용량 자료는 접근 가능한 보관 위치와 판본만 기록한다. 인증이 담긴 주소는 쓰지 않는다. 완료 횟수는 완료된 사이클의 직접 대상에서 계산한다. 가설에 횟수나 순위 사본을 두지 않는다.

### 문서와 연결

- 루트 색인은 OKF v0.3을 표시한다. 하위 색인은 머리말 없이 관리한다. 새 연구 기록은 `type`, `title`, `description`, `x-rf-id`, `x-rf-rev`를 YAML 머리말에 둔다. 연구 결과나 해석이 바뀌면 같은 ID에서 판본을 올린다. 과거 판본은 Git에 남는다.
- 질문과 가설은 폴더로 서로를 소유하지 않는다. 가설에서 관련 질문으로 연결하고, 결론을 사용한 쪽에서 원본으로 연결한다. 각 근거 옆에 무엇에 사용했는지 짧게 쓴다. 역방향 탐색은 링크를 읽어서 한다.
- 결론에 쓰는 인용은 `[LIT-001@2](../literature/LIT-001.md)`처럼 ID와 사용한 판본을 드러낸다. 이 예시는 가설 파일에서의 상대 경로다. 현재 문서가 더 새로우면 해당 ID와 판본을 Git 이력에서 찾아 대조한다. 같은 원자료의 재분석은 원래 관측으로 연결한다.
- 사이클 기록에는 과제 ID, 처음 선택한 기존 가설(없으면 없음)과 관련 문서 링크를 둔다. 실행마다 순번, 실행 ID, 역할, 결과 보고 또는 중단 사실, 넘긴 이유를 실제 순서로 추가한다. 정해진 역할 순서나 횟수를 가정하지 않는다. 답을 기다린 단계와 재개 사유도 순서대로 남긴다. 개인 대화, 인증 정보, 모델의 비공개 추론이나 원시 통신 로그는 싣지 않는다.

### 새 가설의 순위 근거

`research/ranking.md`에는 현재 순서만 둔다. Researcher의 비교 기록은 과제 보고에 넣어 해당 사이클 기록으로 이어지게 한다. 아래는 가상의 예다. 실제 비교에는 가설 원문과 근거 판본으로 가는 상대 링크를 쓴다.

```text
중요도 | H-003 > H-001 | H-003이 맞으면 적용할 수 있는 조건이 더 넓어진다.
신규성 | H-001 > H-003 | H-003의 예측 일부는 이미 LIT-002@1에 있다.
```

축마다 실제 비교한 쌍과 이유를 남긴다. 기존 가설이 없으면 두 목록에 첫 가설을 넣고 비교 상대가 없었음을 밝힌다.
