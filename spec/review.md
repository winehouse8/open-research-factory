---
type: "Specification"
title: "검토와 병합"
description: "Research Reviewer가 승인한 연구 변경을 한 번만 반영한다."
status: "draft"
generated: {"by": "process:codex", "at": "2026-12-31T07:01:26Z"}
sources:
  - id: decisions
    resource: "review_meta.tsv"
    title: "결정 이력"
---

# 검토와 병합

**Researcher가 커밋을 지정하면 실행기가 연구실의 로컬 Git에 제출본을 등록한다.** Research Reviewer가 과제에 판정을 남기고 실행기가 병합한다. 프레임워크 개발은 이 자동 검토의 범위 밖이다.

| 알고 싶은 것 | 확인할 곳 |
|---|---|
| 연구실이 채택한 지식 | [서버의 로컬 Git 저장소 `main`](records.md#arc-store-001) |
| 이번에 검토할 변경 | [기준 커밋과 과제 제출본](#arc-review-013) |
| 왜 보완하거나 승인했나 | [과제 이력](cycle.md#arc-cycle-035)과 [판정 기록](#sys-review-007) |

## 누가 검토하나

### ARC-REVIEW-001

연구 기록 변경이 제출되면 시스템은 해당 변경의 검토를 Research Reviewer에게 배정해야 한다.

[제출본이 확인된 뒤](#arc-review-012)에 과제를 인계한다.

### ARC-REVIEW-003

시스템은 Research Reviewer만 연구 변경의 병합 적합성을 판정할 수 있게 해야 한다.

### ARC-REVIEW-004

시스템은 연구실마다 한 명의 Research Reviewer가 한 번에 한 건만 검토하도록 해야 한다.

## 제출과 검토 인계

### ARC-REVIEW-018

Researcher가 [현재 과제의 CLI](framework.md#arc-frame-015)로 커밋 ID를 제출하면 시스템은 실행기를 통해 지정한 커밋만 [기준 저장소](records.md#arc-store-001)에 해당 과제의 제출본으로 등록해야 한다.

등록해도 `main`은 바뀌지 않는다. 새 가설은 [두 순위표에 먼저 넣는다](selection.md#arc-pick-034).

### ARC-REVIEW-019

시스템은 과제의 작업 공간을 정리한 뒤에도 최초 제출부터 모든 보완본까지 각 판본을 [같은 과제의 이력](cycle.md#arc-cycle-037)에서 다시 열 수 있게 보존해야 한다.

### ARC-REVIEW-017

제출이나 병합의 성공 여부가 불분명하면 시스템은 같은 작업을 다시 시도하기 전에 DB의 과제와 커밋 ID를 [기준 저장소의 실제 처리 결과](records.md#arc-store-018)와 대조해야 한다.

실행기는 처리할 과제와 커밋을 DB에 먼저 기록한다. 재시작 후 등록된 제출본은 그대로 이어 쓴다. 승인한 변경이 이미 `main` 이력에 있다면 [반영 확인](#sys-merge-004)부터 이어 간다.

### ARC-REVIEW-012

Researcher가 지정한 커밋과 기준 저장소에 등록된 해당 과제의 최신 제출본이 일치하면 시스템은 [인계 가능한 시점](execution.md#arc-run-009)에 같은 과제를 Research Reviewer에게 자동으로 넘겨야 한다.

### ARC-REVIEW-015

Researcher가 지정한 커밋과 등록된 최신 제출본이 다르면 시스템은 [원인과 재개 조건](cycle.md#sys-cycle-019)을 남기고 검토 인계를 보류해야 한다.

제출본을 확인하지 못하면 [조회 실패 규칙](records.md#arc-store-018)을 따른다.

## 승인 전에 확인할 사항

### ARC-REVIEW-013

연구 변경을 검토할 때 시스템은 기준 저장소의 최신 `main`과 해당 과제의 최신 제출본을 커밋 ID로 고정해 병합할 변경 전체를 제시해야 한다.

작업 사본의 미제출 변경은 포함하지 않는다. [두 판본을 확인할 수 없으면 해당 단계를 보류한다](records.md#arc-store-018).

### ARC-REVIEW-009

연구 변경을 승인하기 전에 시스템은 Research Reviewer가 [연구실의 디렉터리와 기록 규칙](../content/install.md) 준수 여부를 판정하도록 해야 한다.

### ARC-REVIEW-010

새 가설이 포함된 경우 시스템은 Research Reviewer가 [쌍대비교 기록](selection.md#sys-pick-035)으로 두 순위표의 삽입 위치가 타당한지 확인한 뒤에만 승인을 허용해야 한다.

과학적 판단은 [근거 검토](evidence.md#arc-evid-004)를 따른다.

### SYS-REVIEW-006

기존 가설의 후속 연구나 조사 기록만 제출해도 시스템은 새 가설 파일 없이 검토와 병합을 진행할 수 있게 해야 한다.

## 판정의 기준

### ARC-REVIEW-014

시스템은 [현재 과제의 검토 실행](framework.md#arc-frame-016)이 ORF에 제출한 판정만 연구실의 공식 검토 결과로 인정해야 한다.

보완 요청은 [과제에 남긴 원문](cycle.md#arc-cycle-035)으로 전달한다.

### SYS-REVIEW-007

검토를 마치면 시스템은 [과제 이력](cycle.md#arc-cycle-037)에 판정자, 기준 커밋, 변경 커밋과 판단 이유를 판정과 함께 기록해야 한다.

### SYS-REVIEW-008

검토에서 발견한 문제가 결론의 타당성이나 주요 사용 흐름에 미치는 영향이 작고 수정 비용이 이익보다 크면 시스템은 해당 의견을 병합을 막지 않는 권고로 기록해야 한다.

보완이 필요하면 [ARC-CYCLE-006](cycle.md#arc-cycle-006)에 따라 같은 과제로 돌려보낸다.

## 반영 조건

### ARC-MERGE-007

연구 변경이 여러 건이면 시스템은 연구실의 최신 `main` 대조부터 병합 결과 확인까지 한 건씩 진행해야 한다.

### ARC-MERGE-008

앞선 병합과 충돌하면 시스템은 최신 `main`에 맞춰 고칠 부분을 [같은 과제의 보완 요청](cycle.md#arc-cycle-006)으로 돌려보내야 한다.

보완이나 [사람의 답을 기다리는 동안](cycle.md#arc-cycle-028)에는 다른 건을 검토할 수 있다. 파일 충돌이 없어도 승인 대상이 달라지면 [최신 커밋 쌍](#arc-merge-002)으로 다시 검토한다.

```text
A와 B가 같은 순위표에서 출발 → A를 먼저 병합
B의 삽입 위치가 달라짐 → B의 과제에서 비교 근거를 보완 → 검토자가 최신 판본으로 다시 판정
```

### ARC-MERGE-001

시스템은 연구 변경을 연구실의 `main`에 반영할 때 실행기의 병합 프로그램만 사용해야 한다.

### ARC-MERGE-002

시스템은 병합 시점의 `main`과 과제의 최신 제출본이 [승인한 두 커밋](#arc-review-014)과 각각 일치하고 필수 검사를 통과했을 때만 병합을 집행해야 한다.

둘 중 하나라도 바뀌면 새 판본을 다시 검토한다. 파일 충돌 없이 PI가 `intent.md`만 고쳤을 때도 같다.

### ARC-MERGE-005

제출본이 [연구 기록](../content/install.md) 범위 밖의 파일을 바꾸면 시스템은 해당 제출본을 연구 자동 병합 대상에서 제외해야 한다.

PI가 직접 작성한 [연구 목적](mandate.md#sys-goal-019)은 연구 자동 병합 범위에 포함되지 않는다.

### ARC-MERGE-003

제출본이 집행 조건을 충족하면 시스템은 해당 판본을 한 번만 자동 병합해야 한다.

### SYS-MERGE-004

병합을 시도한 뒤 시스템은 기준 저장소의 `main`에 승인한 변경이 반영된 것을 확인한 경우에만 반영 완료를 보고해야 한다.
