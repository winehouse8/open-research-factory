---
type: "Specification"
title: "검토와 병합"
description: "검토할 경로와 판정자를 정하고 승인된 변경만 연구실 저장소에 반영한다."
status: "draft"
generated: {"by": "process:codex", "at": "2026-12-30T16:50:11Z"}
sources:
  - id: decisions
    resource: "review_meta.tsv"
    title: "결정 이력"
---

# 검토와 병합

**담당 Reviewer가 병합을 결정하고 프로그램이 집행한다.** 과학적 판정은 [가설의 근거](evidence.md)에, 제출·보완 내역은 [과제 이력](cycle.md)에 남는다.

## 누가 검토하나

### ARC-REVIEW-001

연구실 저장소의 풀 리퀘스트(PR)에 `research/` 변경이 있으면 시스템은 해당 변경을 Research Reviewer에게 배정해야 한다.

### ARC-REVIEW-002

연구실 저장소의 PR에 `research/` 밖의 변경이 있으면 시스템은 해당 변경을 Operation Reviewer에게 배정해야 한다.

### ARC-REVIEW-003

시스템은 해당 변경을 담당하는 Reviewer만 그 변경의 병합 적합성을 판정할 수 있게 해야 한다.

### ARC-REVIEW-004

한 Reviewer에게 여러 검토가 배정되면 시스템은 그 Reviewer가 한 번에 한 건만 검토하도록 해야 한다.

### ARC-REVIEW-005

Researcher가 검토할 판본을 제출하면 시스템은 같은 과제에서 담당 Reviewer에게 자동으로 인계해야 한다.

### SYS-REVIEW-006

기존 가설의 후속 연구나 조사 기록만 제출해도 시스템은 새 가설 파일 없이 검토와 병합을 진행할 수 있게 해야 한다.

## 판정의 기준

### SYS-REVIEW-007

검토를 마치면 시스템은 판정자, 기준 커밋, 변경 커밋과 판단 이유를 판정에 연결해야 한다.

### SYS-REVIEW-008

검토에서 발견한 문제가 결론의 타당성이나 주요 사용 흐름에 미치는 영향이 작고 수정 비용이 이익보다 크면 시스템은 해당 의견을 병합을 막지 않는 권고로 기록해야 한다.

보완이 필요하면 [ARC-CYCLE-006](cycle.md#arc-cycle-006)에 따라 같은 과제로 돌려보낸다.

## 반영 조건

### ARC-MERGE-001

시스템은 연구실의 `main`에 변경을 반영할 때 병합 프로그램만 사용해야 한다.

### ARC-MERGE-002

병합 직전에 시스템은 담당 검토자의 승인 범위와 최신 기준·변경 커밋이 일치하고 필수 검사를 통과한 변경만 집행 대상으로 허용해야 한다.

### ARC-MERGE-003

PR이 집행 조건을 충족하면 시스템은 해당 판본을 한 번만 자동 병합해야 한다.

### SYS-MERGE-004

병합을 시도한 뒤 시스템은 원격 `main`에 해당 변경이 반영된 것을 확인한 경우에만 반영 완료를 보고해야 한다.
