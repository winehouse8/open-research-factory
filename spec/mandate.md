---
type: "Specification"
title: "연구 목적과 결정권"
description: "PI가 정하는 범위, 연구자의 자율성과 사람의 결정이 필요한 지점을 구분한다."
status: "draft"
generated: {"by": "process:codex", "at": "2027-01-01T17:31:52Z"}
sources:
  - id: decisions
    resource: "mandate_meta.tsv"
    title: "결정 이력"
---

# 연구 목적과 결정권

**연구실 운영자(PI)는 연구로 무엇을 알아내려는지 `research_goal.md`에 직접 쓴다.** PI는 지금 집중할 방향을 글로 알린다. Director는 다음 연구를 고르고 Researcher는 방법을 정한다.

| 주체 | 맡은 일 |
|---|---|
| PI | 연구할 문제, 중요한 가치 판단과 연구자 수 |
| [개인 AI](../content/personal-ai.md) | PI가 필요할 때 부르는 조력자. 연구 현황 설명과 위임받은 조작 |
| Director | [다음 연구 선택](selection.md#arc-pick-062)과 [논문 작성 제안](#sys-goal-016) |
| Researcher | [연구 방법 선택](methods.md), 조사·실험·분석과 보완 |
| Research Reviewer | [연구 변경의 독립 판정](review.md) |
| 실행기 | [배정 확정](selection.md#arc-pick-051), [과제 인계](cycle.md), 자원 관리, [제출과 병합](review.md#arc-review-018) |

## 목적과 범위

### ARC-GOAL-023

시스템은 자율 연구 역할을 Director, Researcher, Research Reviewer로 구분해야 한다.

Director는 빈 연구자 자리에 할 일을 제안한다. PI의 개인 AI가 대신하는 [사용자 조작](#arc-goal-018)이나 검토 승인은 맡지 않는다.

PI는 [웹 화면](hai.md)에서 직접 운영할 수 있다. [개인 AI와의 대화](hai.md#arc-hai-020)는 사용자가 선택한 도구에서 이뤄진다.

### SYS-GOAL-019

시스템은 PI가 직접 작성한 [연구실 로컬 Git 저장소 루트의 `research_goal.md`](../content/install.md)를 연구 주제 선택과 연구 결과 검토의 기준으로 사용해야 한다.

### ARC-GOAL-020

연구실의 최신 `main`에서 `research_goal.md` 본문을 읽을 수 없거나 내용이 비어 있으면 시스템은 새 연구 선택과 에이전트 실행 시작을 보류해야 한다.

PI는 [HAI에서 원문과 위치](hai.md#sys-hai-025)를 확인하고 서버에서 `research_goal.md`를 수정해 `main`에 커밋한다. 원문을 확인할 수 없으면 [Inbox](hai.md#sys-hai-019)에 이유와 재개 방법을 알린다. [연구 범위 설정](#sys-goal-017)은 그 목적 안에서 지금 다룰 문제를 정한다. 목적 변경은 [연구 자동 병합](review.md#arc-merge-005) 범위 밖이다.

### SYS-GOAL-024

시스템은 PI가 [정한 연구 범위](#sys-goal-017) 안에서 지금 집중할 방향을 글로 전달하고 변경하거나 지울 수 있게 해야 한다.

연구 목적은 [`research_goal.md`](#sys-goal-019)에 한 번만 적는다. [연구실 설정](cli.md#arc-cli-001)의 현재 방향은 PI가 추가로 요청할 일이 있을 때만 쓴다. 비워 두어도 연구를 진행한다. 가설별 우선순위 값은 두지 않는다.

```text
최종 목적    적은 관측으로도 새로운 환경에 적응하는 학습 방법을 찾는다.
현재 방향    정확도가 왜 올랐는지부터 확인하자. 학습 데이터가 늘어서 생긴 효과일 수 있다.
```

### SYS-GOAL-002

PI가 질문, 가설 또는 선행연구를 제시하면 시스템은 첫 가동 전과 [일시정지 중](execution.md#arc-run-007)에도 이를 연구 단서로 접수해야 한다.

기존 질문이나 가설 ID는 없어도 된다. 단서는 [운영 DB](records.md#arc-store-011)에 남는다. 접수로 가동 상태, 연구 방향이나 검토된 기록이 바뀌지 않는다.

### ARC-GOAL-021

Researcher가 과제를 시작하거나 이어받을 때 시스템은 이전 과제의 사용 여부와 관계없이 취소되지 않은 단서를 [개요부터](framework.md#arc-frame-025) 제공해야 한다.

첫 발굴부터 종류별 수와 최근 단서를 보여 준다. [접수 ID](cli.md#sys-cli-008)로 원문을 연다. 최초 전달은 [원문 수정과 취소](cli.md#arc-cli-025)를 제한하지만 검토로 세지 않는다.

### SYS-GOAL-022

Researcher가 단서에 대한 판단을 남기면 시스템은 [접수 ID](cli.md#sys-cli-008)에서 각 과제의 사용 여부와 이유를 확인할 수 있게 해야 한다.

질문·비교·해석에 활용했거나 중요한 후보를 검토해 제외한 경우만 해당 과제에 기록한다. 읽지 않았거나 무관한 단서는 판정할 필요가 없다. PI의 제안도 [통상 검토](review.md#arc-review-001)를 거쳐야 연구 기록이 된다.

### ARC-GOAL-003

연구 범위와 동시 실행 조건을 충족하면 시스템은 Researcher가 정해진 과제에 매번 사람의 승인 없이 착수할 수 있게 해야 한다.

### ARC-GOAL-004

기존 가설이 소진돼도 시스템은 같은 연구 문제 안에서 새 하위 질문과 접근법을 탐색할 수 있게 해야 한다.

### ARC-GOAL-005

연구 문제 자체를 바꾸려 할 때 시스템은 PI의 동의를 받기 전까지 변경된 범위의 연구 착수를 보류해야 한다.

## 사람에게 물을 때

### SYS-GOAL-006

사실 확인으로 해결할 수 있는 문제가 생기면 시스템은 PI에게 묻기 전에 기존 기록 검토나 추가 조사를 먼저 시도해야 한다.

### SYS-GOAL-015

연구 의도나 중요한 가치 판단이 필요하면 시스템은 [Inbox](hai.md#sys-hai-015)에서 PI에게 결정을 요청해야 한다.

### SYS-GOAL-016

Director가 [검토된 연구 성과](records.md#arc-store-001)를 종합해 논문을 쓸 단계라고 판단하면 시스템은 근거와 한계를 담은 [Inbox 요청](hai.md#sys-hai-015)으로 PI에게 논문 작성 여부를 물어야 한다.

Director는 [다음 연구를 고를 때](selection.md#arc-pick-069) 누적된 결과로 어떤 새 주장을 뒷받침할 수 있는지 살핀다. 제안에는 미해결 문제, 선행연구에 비해 새롭게 알아낸 점, 이를 뒷받침하는 연구 기록의 판본, 가장 강한 반론과 남은 한계를 적는다. 작성 여부는 PI가 정한다. 응답으로 논문 작성이나 외부 제출이 자동으로 시작되지는 않는다.

### ARC-GOAL-025

논문 작성 여부에 대한 답을 기다리는 동안에도 시스템은 기존 조건에 따라 연구 배정과 진행을 계속해야 한다.

제안은 연구실 차원의 요청이다. 과제를 만들거나 연구자 자리를 차지하지 않는다. Director는 기존 요청과 PI의 답변 또는 거절을 확인하고 같은 제안을 반복하지 않는다.

## 실행기 조작 범위

### SYS-GOAL-017

시스템은 PI가 연구 범위와 동시 실행할 연구자 수를 설정할 수 있게 해야 한다.

### ARC-GOAL-018

개인 AI가 [조작](cli.md#arc-cli-001)을 요청하면 시스템은 [공용 API](framework.md#arc-frame-009)에서 PI가 위임한 범위에 속하는 변경만 허용해야 한다.

[연구 방향](#sys-goal-024)이나 [탐험 목표](selection.md#sys-pick-057)를 바꿔도 이미 선택한 과제는 [기존 선택을 유지한다](selection.md#arc-pick-012).
