---
type: "Specification"
title: "검토와 병합"
description: "Research Reviewer가 승인한 연구 변경을 한 번만 반영한다."
status: "draft"
generated: {"by": "process:codex", "at": "2026-12-31T04:45:43Z"}
sources:
  - id: decisions
    resource: "review_meta.tsv"
    title: "결정 이력"
---

# 검토와 병합

**연구 변경의 병합은 Research Reviewer가 결정하고 프로그램이 집행한다.** 프레임워크 개발은 이 자동 검토의 범위 밖이다. 과학적 판정은 [가설의 근거](evidence.md)에, 제출·보완 내역은 [과제 이력](cycle.md)에 남는다.

## 누가 검토하나

### ARC-REVIEW-001

연구실의 풀 리퀘스트(PR)에 연구 기록 변경이 있으면 시스템은 해당 변경의 검토를 Research Reviewer에게 배정해야 한다.

### ARC-REVIEW-003

시스템은 Research Reviewer만 연구 변경의 병합 적합성을 판정할 수 있게 해야 한다.

### ARC-REVIEW-004

한 Research Reviewer에게 여러 검토가 배정되면 시스템은 그 검토자가 한 번에 한 건만 검토하도록 해야 한다.

### ARC-REVIEW-005

Researcher가 검토할 판본을 제출하면 시스템은 [인계 가능한 시점](execution.md#arc-run-009)에 같은 과제를 Research Reviewer에게 자동으로 넘겨야 한다.

## 승인 전에 확인할 사항

### ARC-REVIEW-009

연구 변경을 승인하기 전에 시스템은 Research Reviewer가 [연구실의 디렉터리와 기록 규칙](../content/install.md) 준수 여부를 판정하도록 해야 한다.

### ARC-REVIEW-010

새 가설이 포함된 경우 시스템은 Research Reviewer가 [쌍대비교 기록](selection.md#sys-pick-035)으로 두 순위표의 삽입 위치가 타당한지 확인한 뒤에만 승인을 허용해야 한다.

과학적 판단은 [근거 검토](evidence.md#arc-evid-004)를 따른다.

### SYS-REVIEW-006

기존 가설의 후속 연구나 조사 기록만 제출해도 시스템은 새 가설 파일 없이 검토와 병합을 진행할 수 있게 해야 한다.

## 판정의 기준

### SYS-REVIEW-007

검토를 마치면 시스템은 판정자, 기준 커밋, 변경 커밋과 판단 이유를 판정에 연결해야 한다.

### SYS-REVIEW-008

검토에서 발견한 문제가 결론의 타당성이나 주요 사용 흐름에 미치는 영향이 작고 수정 비용이 이익보다 크면 시스템은 해당 의견을 병합을 막지 않는 권고로 기록해야 한다.

보완이 필요하면 [ARC-CYCLE-006](cycle.md#arc-cycle-006)에 따라 같은 과제로 돌려보낸다.

## 반영 조건

### ARC-MERGE-006

시스템은 마지막 검토자의 실행과 검토 의견까지 사이클 기록에 포함된 판본에만 최종 승인을 연결해야 한다.

같은 검토 실행에서 의견을 먼저 기록하고 최종 판본을 확인해 승인한다. 이후의 승인·병합 사실은 [과제 이력](hai.md#sys-hai-007)과 해당 PR에서 확인한다. 승인 후에 파일을 다시 수정하면 [ARC-MERGE-002](#arc-merge-002)의 판본 확인을 통과할 수 없다.

### ARC-MERGE-001

시스템은 연구 변경을 연구실의 `main`에 반영할 때 병합 프로그램만 사용해야 한다.

### ARC-MERGE-002

시스템은 승인된 기준·변경 커밋이 최신 커밋 쌍과 일치하고 PR 전체에 승인과 필수 검사 통과가 확인된 경우에만 병합 집행을 허용해야 한다.

### ARC-MERGE-005

PR에 연구 기록 외의 변경이 있으면 시스템은 해당 PR을 연구 자동 병합 대상에서 제외해야 한다.

### ARC-MERGE-003

PR이 집행 조건을 충족하면 시스템은 해당 판본을 한 번만 자동 병합해야 한다.

### SYS-MERGE-004

병합을 시도한 뒤 시스템은 원격 `main`에 해당 변경이 반영된 것을 확인한 경우에만 반영 완료를 보고해야 한다.
