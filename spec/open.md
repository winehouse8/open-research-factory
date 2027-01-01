---
type: "Discussion"
title: "논의 중인 선택"
description: "아직 합의하지 않은 선택과 논의 결과가 반영된 명세를 안내한다."
status: "draft"
generated: {"by": "process:codex", "at": "2027-01-01T09:45:35Z"}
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
  - id: methods
    resource: "methods.md"
    title: "문헌 조사와 실험"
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

## 가설 목록을 처음 열 때 어떤 순서가 좋을까?

[두 순위별 정렬](hai.md#sys-hai-040)은 유지한다. 처음 열 때 Importance를 먼저 보여 줄지, 최근 근거가 달라진 가설을 먼저 보여 줄지는 미정이다. 어느 쪽이든 화면에서 고른 순서는 Director의 선택을 구속하지 않는다.

## 앞서 결정한 사항

- [병행 연구](selection.md#arc-pick-068) · Director가 연구 내용이 겹치는지 판단하고 실행기는 [과제와 가설의 점유](cycle.md#arc-cycle-038)를 관리한다.
- [질문 Revisit](methods.md#sys-method-012) · 현재 답을 다시 살피고 [더 나은 질문을 찾은 이유](questions.md#sys-question-008)를 연결한다.
- [관측 공유](cycle.md#sys-cycle-042) · [배정할 때](selection.md#arc-pick-069)와 [비용이 큰 작업 및 제출 전](methods.md#sys-method-011)에 새 근거를 살핀다.
- [검토 대기](cycle.md#sys-cycle-043) · 한 명이 검토하는 동안 독립적인 일을 계속한다. 기다린 시간과 보완 이유는 과제별로 확인한다.

**연구자 빈자리** · [기존 과제 우선](execution.md#arc-run-004) 후 [독립적으로 가능한 연구로 자리를 채운다](execution.md#arc-run-018). 다른 과제의 결과를 기다리기 위해 일부 자리를 예약하지 않는다.

**연구실 저장소 논의 종료** · [로컬 Git의 기준 판본](records.md#arc-store-001), [과제별 제출과 병합](review.md#arc-review-018), [HAI에서 경로 확인](hai.md#sys-hai-024)에 반영했다.
