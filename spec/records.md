---
type: "Specification"
title: "연구 저장소와 지식의 연결"
description: "연구자가 바뀌어도 검토된 원본과 근거를 다시 찾는 방법을 정한다."
status: "draft"
generated: {"by": "process:codex", "at": "2026-12-31T04:45:43Z"}
sources:
  - id: decisions
    resource: "records_meta.tsv"
    title: "결정 이력"
---

# 연구 저장소와 지식의 연결

**연구실의 지식은 연구실의 GitHub 저장소에서 이어진다.** 연구실 구조와 작성 형식은 [설치 지시서](../content/install.md)에 있다.

| 무엇을 찾나 | 출발점 |
|---|---|
| 연구 목적 | [목적과 범위](mandate.md#sys-goal-011) |
| 진행 중인 작업과 담당자 | [과제 이력](cycle.md) |
| 한 사이클에서 남긴 판단 | [사이클 기록](cycle.md#arc-cycle-016) |
| 답을 바꾼 근거 | [질문과 가설](questions.md), [문헌과 실험](methods.md) |

## 지식의 기준

### ARC-STORE-001

시스템은 각 연구실의 GitHub 저장소에서 검토 후 `main`에 반영된 판본을 연구 지식의 기준으로 삼아야 한다.

### ARC-STORE-011

시스템은 과제와 실행 이력, [접수한 연구 단서](cli.md#sys-cli-008), Inbox 요청과 답변, 알림 및 연구실 설정을 서버의 로컬 DB에서 관리해야 한다.

개인 AI의 대화는 연구실에 저장하지 않는다. 운영에 필요한 것은 [공용 API](framework.md#arc-frame-009)로 제출된 내용이다.

과제에서 검토를 마친 기록은 [사이클 기록](cycle.md#arc-cycle-016)으로 남긴다. 화면에 표시할 가설 순위나 판정을 DB에 따로 저장해도, [검토된 원본](#arc-store-001)은 하나다.

### ARC-STORE-002

에이전트가 연구실 기록을 읽기 시작하면 시스템은 등록된 인증 정보로 GitHub에서 해당 저장소의 최신 `main`을 직접 확인해야 한다.

### ARC-STORE-009

연구실에 목적 문서가 있으면 시스템은 해당 판본의 목적과 하위 목표를 실행 문맥에 제공해야 한다.

### SYS-STORE-008

연구자가 바뀌어도 시스템은 이전 담당자의 대화 세션 없이 질문에서 관련 가설과 연구 근거를 찾을 수 있게 해야 한다.

## 원본을 찾는 방법

### SYS-STORE-006

연구자가 지식을 찾을 때 시스템은 OKF v0.3 색인에서 문서별 한 줄 설명과 본문 링크를 제공해야 한다.

### ARC-STORE-007

한 결과를 다른 문서에서도 사용할 때 시스템은 상세 내용을 복제하지 않고 원본을 가리키는 상대 Markdown 링크를 사용해야 한다.

[근거를 인용하는 법](evidence.md#sys-evid-005)과 [정정·철회의 영향](evidence.md#arc-evid-007)은 근거 판정 명세에서 다룬다.
