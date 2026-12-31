---
type: "Discussion"
title: "논의 중인 선택"
description: "GitHub에 연구 변경을 올리는 주체를 비교한다."
status: "draft"
generated: {"by": "process:codex", "at": "2026-12-31T06:21:56Z"}
sources:
  - id: review
    resource: "review.md"
    title: "검토와 병합"
  - id: cycle
    resource: "cycle.md"
    title: "연구 한 사이클"
---

# 논의 중인 선택

## 누가 GitHub에 연구 변경을 올릴까?

**미결** · 최초 제출과 보완 때 누가 Git과 GitHub CLI를 호출할지 정한다.

| 선택 | Researcher가 마치는 일 | 실행기가 이어받는 일 |
|---|---|---|
| Researcher가 올림 | 과제 브랜치에 푸시하고 PR과 커밋을 보고 | 원격 제출본 확인과 인계 |
| 실행기가 올림 | 연구 변경을 커밋하고 그 커밋을 제출 | 과제 브랜치 푸시, PR 개설 또는 갱신, 원격 제출본 확인과 인계 |

전자는 연구자가 전송 과정을 직접 다룬다. 후자는 중단 후 전송을 이어갈 때 연구 모델을 다시 호출할 필요가 줄어든다.

어느 쪽이든 [검토 대상은 원격 PR](review.md#arc-review-013)이고 [보완 요청은 ORF 과제](cycle.md#arc-cycle-035)에 남는다. [검토 의견을 포함한 최종본](review.md#arc-merge-006)도 같은 PR에서 확인한다.
