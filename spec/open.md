---
type: "Discussion"
title: "논의 중인 선택"
description: "아직 합의하지 않은 선택과 논의 결과가 반영된 명세를 안내한다."
status: "draft"
generated: {"by": "process:codex", "at": "2027-01-01T09:09:59Z"}
sources:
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

## Director가 한 자리만 채우면 어떻게 할까?

[연구자 두 자리가 비었을 때](execution.md#arc-run-018) 독립적으로 할 수 있는 일도 두 개 있다. Director는 먼저 한 실험의 결과를 본 뒤 다음 질문을 고르고 싶어서 한 건만 제안했다.

- 현재 [상시 가동](execution.md#arc-run-016) 원칙을 따르면 다른 일을 할 수 있는 자리는 계속 채운다.
- 대안으로 Director가 기다리는 이유와 다시 판단할 사건을 명시할 때만 일부 자리를 비울 수 있게 할 수 있다. 이 경우 결과가 오기 전에 반복 호출하지 않을 조건도 필요하다.

## 가설 목록을 처음 열 때 어떤 순서가 좋을까?

[두 순위별 정렬](hai.md#sys-hai-040)은 유지한다. 처음 열 때 Importance를 먼저 보여 줄지, 최근 근거가 달라진 가설을 먼저 보여 줄지는 미정이다. 어느 쪽이든 화면에서 고른 순서는 Director의 선택을 구속하지 않는다.

## 앞서 결정한 사항

**연구실 저장소 논의 종료** · [로컬 Git의 기준 판본](records.md#arc-store-001), [과제별 제출과 병합](review.md#arc-review-018), [HAI에서 경로 확인](hai.md#sys-hai-024)에 반영했다.
