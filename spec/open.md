---
type: "Discussion"
title: "논의 중인 선택"
description: "아직 합의하지 않은 선택과 논의 결과가 반영된 명세를 안내한다."
status: "draft"
generated: {"by": "process:codex", "at": "2027-01-01T09:22:46Z"}
sources:
  - id: questions
    resource: "questions.md"
    title: "연구 질문과 가설"
  - id: cycle
    resource: "cycle.md"
    title: "연구 한 사이클"
  - id: selection
    resource: "selection.md"
    title: "다음 연구 선택"
  - id: execution
    resource: "execution.md"
    title: "상시 실행과 실험 자원"
  - id: review
    resource: "review.md"
    title: "검토와 병합"
  - id: records
    resource: "records.md"
    title: "연구 저장소와 지식의 연결"
  - id: hai
    resource: "hai.md"
    title: "연구 현황과 사람의 개입"
---

# 논의 중인 선택

**아래 선택은 아직 구현 기준에 넣지 않았다.** 새 연구실에서 처음부터 시작하는 전제로 검토한다.

## 비동기로 일할 때 무엇이 같은 연구인가?

[현재 명세](selection.md#arc-pick-054)는 같은 범위의 질문 발굴과 같은 질문의 가설 발굴을 각각 한 건으로 제한한다. 그래서 질문이 하나도 없는 연구실에서는 첫 연구를 한 명만 시작할 수 있다.

- 유지하면 중복 조사를 줄이기 쉽지만 같은 질문 안에서 서로 다른 설명을 동시에 찾기도 어렵다.
- 대안은 Director가 이번에 확인할 의문과 이미 진행 중인 조사의 차이를 설명할 수 있을 때 발굴을 병행하는 것이다. 같은 기존 가설의 [단일 점유](cycle.md#arc-cycle-038)는 유지한다.

## 다른 과제의 새 발견을 언제 확인할까?

[관측과 출처](cycle.md#sys-cycle-042)는 이미 다른 과제에서 찾을 수 있다. 판단에 영향을 줄 소식을 놓치지 않으려면 다음 두 시점을 검토할 수 있다.

- Director가 배정할 때 지난 판단 이후 달라진 근거와 미해결 반례를 확인한다.
- Researcher가 많은 자원을 쓰거나 결론을 제출하기 전에 관련 과제의 새 관측을 확인한다. 미검토 관측은 단서로만 사용한다.

## 연구 질문도 바뀔 때 이전 판단을 어떻게 이어 갈까?

[현재 답의 변화](questions.md#sys-question-003)는 남지만, 기존 질문으로는 설명을 구별하지 못해 더 좋은 질문으로 바꾼 이유를 어디서 찾을지는 미정이다. 새 질문이 생겼을 때 기존 질문과 전환의 계기가 된 관측을 [현재 기록 방식](records.md#arc-store-007)으로 연결하는 안을 검토한다.

## 검토보다 제출이 빨라지면 어떻게 할까?

[한 명이 검토](review.md#arc-review-004)하는 동안 다른 연구자들은 새 연구를 진행한다. 수시로 [기준 판본](selection.md#arc-pick-066)이 바뀌어 배정 제안을 다시 하거나 제출본을 보완하는 비용도 생긴다. 우선 과제 이력에서 검토 대기 시간과 같은 변경을 반복한 이유를 확인하는 안을 검토한다. 검토가 느려진다는 이유로 일률적으로 연구자 수를 줄이는 결정은 내리지 않았다.

## 가설 목록을 처음 열 때 어떤 순서가 좋을까?

[두 순위별 정렬](hai.md#sys-hai-040)은 유지한다. 처음 열 때 Importance를 먼저 보여 줄지, 최근 근거가 달라진 가설을 먼저 보여 줄지는 미정이다. 어느 쪽이든 화면에서 고른 순서는 Director의 선택을 구속하지 않는다.

## 앞서 결정한 사항

**연구자 빈자리** · [기존 과제 우선](execution.md#arc-run-004) 후 [독립적으로 가능한 연구로 자리를 채운다](execution.md#arc-run-018). 다른 과제의 결과를 기다리기 위해 일부 자리를 예약하지 않는다.

**연구실 저장소 논의 종료** · [로컬 Git의 기준 판본](records.md#arc-store-001), [과제별 제출과 병합](review.md#arc-review-018), [HAI에서 경로 확인](hai.md#sys-hai-024)에 반영했다.
