---
type: "Specification"
title: "연구 목적과 결정권"
description: "PI가 정하는 범위, 연구자의 자율성과 사람의 결정이 필요한 지점을 구분한다."
status: "draft"
generated: {"by": "process:codex", "at": "2027-01-01T10:23:03Z"}
sources:
  - id: decisions
    resource: "mandate_meta.tsv"
    title: "결정 이력"
---

# 연구 목적과 결정권

**연구실 운영자(PI)가 직접 쓴 `intent.md`가 연구실의 최종 목적이다.** PI는 지금 집중할 방향을 글로 알린다. Director는 다음 연구를 고르고 Researcher는 방법을 정한다.

| 주체 | 맡은 일 |
|---|---|
| PI | 연구할 문제, 중요한 가치 판단과 연구자 수 |
| [개인 AI](../content/personal-ai.md) | PI가 필요할 때 부르는 조력자. 연구 현황 설명과 위임받은 조작 |
| Director | [지금 연구할 의문과 선택 이유](selection.md#arc-pick-062) 제안 |
| Researcher | [연구 방법 선택](methods.md), 조사·실험·분석과 보완 |
| Research Reviewer | [연구 변경의 독립 판정](review.md) |
| 실행기 | [배정 확정](selection.md#arc-pick-051), [과제 인계](cycle.md), 자원 관리, [제출과 병합](review.md#arc-review-018) |

## 목적과 범위

### ARC-GOAL-023

시스템은 자율 연구 역할을 Director, Researcher, Research Reviewer로 구분해야 한다.

Director는 빈 연구자 자리에 할 일을 제안한다. PI의 개인 AI가 대신하는 [사용자 조작](#arc-goal-018)이나 검토 승인은 맡지 않는다.

PI는 [웹 화면](hai.md)에서 직접 운영할 수 있다. [개인 AI와의 대화](hai.md#arc-hai-020)는 사용자가 선택한 도구에서 이뤄진다.

### SYS-GOAL-019

시스템은 PI가 직접 작성한 [연구실 로컬 Git 저장소 루트의 `intent.md`](../content/install.md)를 모든 연구와 검토의 목적 기준으로 사용해야 한다.

### ARC-GOAL-020

연구실의 최신 `main`에서 `intent.md` 본문을 읽을 수 없거나 내용이 비어 있으면 시스템은 새 연구 선택과 에이전트 실행 시작을 보류해야 한다.

PI는 [HAI에서 원문과 위치](hai.md#sys-hai-025)를 확인하고 서버에서 `intent.md`를 수정해 `main`에 커밋한다. 원문을 확인할 수 없으면 [Inbox](hai.md#sys-hai-019)에 이유와 재개 방법을 알린다. [연구 범위 설정](#sys-goal-017)은 그 목적 안에서 지금 다룰 문제를 정한다. 목적 변경은 [연구 자동 병합](review.md#arc-merge-005) 범위 밖이다.

### SYS-GOAL-024

시스템은 PI가 [정한 연구 범위](#sys-goal-017) 안에서 지금 집중할 방향을 글로 전달하고 변경하거나 지울 수 있게 해야 한다.

[연구실 설정](cli.md#arc-cli-001)에 쓴 방향은 다음 연구를 고를 때 참고한다. 방향을 적지 않아도 `intent.md`에서 시작할 수 있다. 가설별 우선순위 값은 두지 않는다.

```text
최종 목적    적은 관측으로도 새로운 환경에 적응하는 학습 방법을 찾는다.
현재 방향    정확도가 왜 올랐는지부터 확인하자. 학습 데이터가 늘어서 생긴 효과일 수 있다.
```

### SYS-GOAL-002

PI가 질문, 가설 또는 선행연구를 제시하면 시스템은 첫 가동 전과 [일시정지 중](execution.md#arc-run-007)에도 이를 연구 단서로 접수해야 한다.

기존 질문이나 가설 ID는 없어도 된다. 단서는 [운영 DB](records.md#arc-store-011)에 남는다. 접수로 가동 상태, 연구 방향이나 검토된 기록이 바뀌지 않는다.

### ARC-GOAL-021

Researcher가 연구를 시작하거나 이어받을 때 시스템은 해당 과제에 전달한 미검토 단서의 목록을 먼저 보여 주고 [접수 ID](cli.md#sys-cli-008)로 전달 당시의 원문을 열 수 있게 해야 한다.

연구를 시작하거나 이어받을 때 미검토 단서를 모두 과제에 전달한다. 이때부터 [수정·삭제가 제한된다](cli.md#arc-cli-025). [원문은 필요한 항목만 연다](framework.md#arc-frame-025).

### SYS-GOAL-022

Researcher가 단서를 검토하면 시스템은 해당 접수 ID에서 검토한 과제와 단서의 사용 여부 및 이유를 확인할 수 있게 해야 한다.

첫 가동 전에 받은 단서도 [첫 발굴](methods.md#sys-method-009)에서 확인한다. 단서를 과제에 전달해도 사용 여부와 이유를 남기기 전까지 다음 연구자에게 계속 제공한다. 여러 과제가 동시에 검토하면 접수 내역에는 첫 판정을, 각 과제의 이력에는 해당 판정을 남긴다. PI의 제안도 [통상 검토](review.md#arc-review-001)를 거쳐야 연구 기록이 된다.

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

연구 결과가 논문화할 단계라고 판단하면 시스템은 Inbox에서 근거와 한계를 제시하며 PI에게 논문 작성 여부를 물어야 한다.

## 실행기 조작 범위

### SYS-GOAL-017

시스템은 PI가 연구 범위와 동시 실행할 연구자 수를 설정할 수 있게 해야 한다.

### ARC-GOAL-018

개인 AI가 [조작](cli.md#arc-cli-001)을 요청하면 시스템은 [공용 API](framework.md#arc-frame-009)에서 PI가 위임한 범위에 속하는 변경만 허용해야 한다.

[연구 방향](#sys-goal-024)이나 [탐험 목표](selection.md#sys-pick-057)를 바꿔도 이미 선택한 과제는 [기존 선택을 유지한다](selection.md#arc-pick-012).
