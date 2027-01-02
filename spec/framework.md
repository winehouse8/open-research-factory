---
type: "Specification"
title: "프레임워크 구성과 설치"
description: "프레임워크 구성, 설치 절차와 연구실별 역할 지침을 설명한다."
status: "draft"
generated: {"by": "process:codex", "at": "2027-01-02T14:58:24Z"}
sources:
  - id: decisions
    resource: "framework_meta.tsv"
    title: "결정 이력"
---

# 프레임워크 구성과 설치

**Director가 제안한 과제를 실행기가 확정하고 담당자 간 인계와 기록을 관리한다. 실험 환경은 각 연구실에서 준비한다.** 아래는 Open Research Factory를 개발할 때의 목표 구조다. 아직 구현하지 않은 경로도 포함한다.

## 판단의 경계

### ARC-FRAME-021

연구 결과를 검토할 때 시스템은 문구 일치나 설명 분량을 과학적 타당성의 자동 승인·반려 조건으로 사용하지 않아야 한다.

실행기는 권한·판본·필수 기록·참조·순서처럼 재현 가능한 사실을 검사한다. [방법 선택](selection.md#arc-pick-005)은 Researcher가 맡는다. 예를 들어 실행기는 검토한 판본과 반영할 판본이 일치하는지 확인하고, 검토자는 해당 판본의 근거가 가설 판정을 뒷받침하는지 [독립적으로 판단한다](evidence.md#arc-evid-004).

## 개발 저장소

```text
open-research-factory/
├── README.md
├── FRAMEWORK_PHILOSOPHY.md   시스템 명세의 바탕이 되는 최상위 설계 원칙
├── AGENTS.md
├── DEVELOPMENT.md            개발과 검증 방법
├── LICENSE
├── spec/                     시스템 요구사항과 핵심 아키텍처
├── content/                  배포할 설치 지시서와 에이전트 지침
│   ├── install.md
│   ├── personal-ai.md
│   └── prompts/
├── src/                      Rust 서버·연구 실행기·CLI와 외부 시스템 연결
├── web/                      연구 현황·Inbox·설정 화면
└── tests/                    요구사항 ID로 추적하는 검증
```

### ARC-FRAME-001

프레임워크를 구성할 때 시스템은 위 최상위 디렉터리별로 명세, 배포 콘텐츠, 실행기, 화면과 검증을 구분해야 한다.

## 한 연구실의 실행 구조

### ARC-FRAME-007

시스템은 [웹 화면](hai.md)을 제공하는 서버와 연구 실행기를 하나의 Rust 프로그램으로 제공해야 한다.

### ARC-FRAME-008

시스템은 [연구 사이클](cycle.md)에서 실행기만 DB의 과제 단계와 담당자를 변경할 수 있게 해야 한다.

### ARC-FRAME-009

시스템은 웹 화면과 [명령줄 도구(CLI)](cli.md)가 같은 서버 API를 통해 연구 현황 조회, 연구 단서 제출과 [수정·삭제](cli.md#sys-cli-023), Inbox 처리와 운영 설정을 수행하도록 해야 한다.

### ARC-FRAME-029

[검토한 변경 원문](hai.md#sys-hai-023)을 한 연결로 전송하는 동안 시스템은 다른 연결의 연구 요청을 전송 완료까지 미루지 않고 처리해야 한다.

변경을 읽는 데 걸리는 시간은 연구자와 무관하다. 예를 들어 사용자가 실험 기록을 내려받는 동안에도 연구자는 관측을 남길 수 있다. [과제 상태 변경](#arc-frame-008)은 실행기가 계속 맡는다.

### ARC-FRAME-010

같은 Inbox 요청에 여러 응답이 들어오면 시스템은 웹과 CLI를 통틀어 요청 ID당 한 번만 답변 또는 거절을 확정해야 한다.

```mermaid
flowchart TD
    Web["컴퓨터 · iPhone의 웹 화면"] <--> API["공용 API · ARC-FRAME-009"]
    AI["PI의 개인 AI · ARC-GOAL-018"] <--> CLI["CLI"] <--> API
    API <--> Lab["서버와 연구 실행기 · ARC-FRAME-007"]
    Lab <-->|운영 상태 · ARC-STORE-011| DB[("로컬 DB")]
    Lab <-->|판본 조회 · 제출 · 병합| Git["서버의 로컬 Git · ARC-STORE-001"]
    Director["Director"] <-->|연구 현황 · 전략 · 배정과 논문 제안 · ARC-FRAME-024| CLI
    Roles["Researcher · Research Reviewer"] <-->|현재 과제 · ARC-FRAME-015| CLI
    Roles <-->|편집 · 로컬 커밋| Work["과제별 Git 작업 사본 · ARC-CYCLE-032"]
    Work -->|제출한 커밋 · ARC-REVIEW-018| Lab
    Roles -.->|필요할 때 사용| Tools["연구실이 준비한 도구"]
```

[개인 AI](../content/personal-ai.md)는 CLI로 필요한 정보를 읽는다. [운영 상태와 연구 지식](records.md#arc-store-011)은 구분해 저장한다. 실험 코드는 Python 등 실험에 적합한 언어로 작성할 수 있다.

## 로컬 Git과 작업 공간

### ARC-FRAME-019

시스템은 외부 Git 호스팅 계정이나 원격 저장소 없이 연구실의 설치부터 연구 변경의 병합까지 지원해야 한다.

GitHub 로그인, 토큰과 풀 리퀘스트(PR)는 필요 없다. 외부 공유는 운영자가 별도로 선택한다. ORF는 외부 사본과 자동으로 동기화하지 않는다. 모델 호출과 [인터넷 문헌 조사](methods.md#sys-method-007)의 연결 조건은 별개다.

### ARC-FRAME-020

시스템은 모든 연구 에이전트가 기준 저장소와 운영 DB를 직접 변경하지 못하게 해야 한다.

연구자는 [과제별 작업 사본](cycle.md#arc-cycle-032)에 커밋한다. 세 역할은 [ORF CLI](records.md#arc-store-020)로 기준 판본을 조회한다. 기준 저장소에 연결한 작업 트리만으로는 쓰기 권한이 분리되지 않는다.

## 실행기와 담당자의 통신

### ARC-FRAME-025

에이전트에게 정보를 제공할 때 시스템은 현재 단계에 필수인 내용과 에이전트가 요청한 범위만 펼치고, 나머지 자료는 어디서 찾는지 안내해야 한다.

이 원칙(Progressive Disclosure)은 시작·인계·재개와 이후 CLI·API 조회에 모두 적용한다. [`research_goal.md` 전문](records.md#arc-store-014)과 [역할 지침](#arc-frame-013)은 시작할 때 필요하다. 도구 없이 분석만 맡은 모델에는 연구 목적과 범위, 역할 지침과 추가 지침을 주고 실행용 시작 지침은 보내지 않는다. 보완할 때는 [이번 요청의 원문과 판본](cycle.md#arc-cycle-036)도 필요하다. 기본 지침은 역할의 판단 기준과 지금 할 일에 집중한다. 실행기가 보장하는 절차를 반복하지 않는다. 실험 실행법처럼 특정 작업에만 필요한 설명은 찾는 방법을 알려 주고 요청할 때 보여 준다. 질문·가설 전체 목록이나 과거 보고를 매번 전달하지 않는다. [색인과 과제 이력](#arc-frame-006)에서 필요한 자료를 찾아 연다.

ID를 알면 바로 연다. 연결된 기록은 [같은 판본](records.md#arc-store-017)에서 확인한다.

저장할 때도 이 순서로 다시 찾을 수 있게 한다. 예를 들어 [배정 이유와 당시 전략](selection.md#sys-pick-064), [중간 관측과 출처](cycle.md#sys-cycle-026), [보완 사유와 판본](cycle.md#arc-cycle-035)은 해당 과제에서 찾아간다. 실행 순서는 [과제 이력](cycle.md#sys-cycle-021)에서 확인한다.

```text
질문을 찾을 때     제목과 한 줄 설명
질문을 고르면      현재 답과 아직 풀리지 않은 의문
근거를 확인할 때   연결된 실험이나 문헌의 원문
```

### ARC-FRAME-026

에이전트에게 목록의 일부만 보여 줄 때 시스템은 남은 항목이 있음을 알리고 이어서 조회할 방법을 제공해야 한다.

### ARC-FRAME-024

Director가 CLI와 [공용 API](#arc-frame-009)를 사용할 때 시스템은 현재 연구실의 자료 조회, [전략 파일 갱신](records.md#arc-store-027), 해당 실행의 [배정 제안](selection.md#arc-pick-062)과 [논문 작성 여부 요청](mandate.md#sys-goal-016)만 허용해야 한다.

Director는 과제를 점유하지 않는다. 실행기의 [확정 절차](selection.md#arc-pick-051)를 거쳐야 과제가 생긴다. Director에게 연구 기록이나 PI 설정을 수정하거나 병합을 승인할 권한은 없다.

### ARC-FRAME-015

연구 에이전트가 과제를 수행할 때 시스템은 기존 CLI와 Rust 서버 API를 통해 과제 이력 조회, 관측·요청·보고와 검토 판정 제출을 처리해야 한다.

### ARC-FRAME-023

연구 에이전트가 결과 제출, 검토 판정 또는 도움 요청을 미리 보면 시스템은 상태를 바꾸지 않고 실행할 때와 같은 검사를 해야 한다.

미리 보기에 성공해도 인계나 승인은 일어나지 않는다. 실제 실행할 때는 그 시점의 권한과 판본을 다시 확인한다.

### ARC-FRAME-016

에이전트가 과제에 기록을 제출하면 시스템은 그 연구실에서 현재 과제를 점유한 실행에 배정된 역할의 동작만 허용해야 한다.

| 실행 주체 | 과제에 제출하는 내용 |
|---|---|
| Researcher와 Research Reviewer 공통 | [관측과 출처](cycle.md#sys-cycle-026), [Inbox 요청](hai.md#sys-hai-015), [실행 보고](cycle.md#arc-cycle-004) |
| Researcher | [실험 시도와 자원 점유 상태](execution.md#arc-run-014), [최초 제출과 보완](review.md#arc-review-018)에 쓸 로컬 커밋 ID |
| Research Reviewer | 보완 요청 또는 [해당 판본의 병합 판정](review.md#sys-review-007) |

[사용자 CLI의 변경 범위](cli.md#arc-cli-001)는 그대로다. [제출본 등록](review.md#arc-review-018), [인계](cycle.md#arc-cycle-024)와 [병합 집행](review.md#arc-merge-001)은 실행기가 맡는다.

### ARC-FRAME-028

Codex로 역할 실행을 시작하면 시스템은 그 시점에 [해당 역할에 지정된 모델과 Effort](cli.md#sys-cli-036)를 실행이 끝날 때까지 적용해야 한다.

다음 실행에서 설정을 바꿔도 [기존 실행의 기록](hai.md#sys-hai-057)은 유지한다.

## 공통 지침과 연구실별 지침

### ARC-FRAME-003

시스템은 공통 역할 지침과 연구 운영 도구를 프레임워크에서 공급해야 한다.

### ARC-FRAME-006

시스템은 세 연구 역할에 [연구 목적을 읽은 뒤](records.md#arc-store-014) 루트 `index.md`와 요약에서 시작해 질문·가설, CLI의 [과제 이력](cycle.md#sys-cycle-021)과 판단에 필요한 원자료를 해당 판본에서 찾는 방법을 지침으로 제공해야 한다.

연구실에서 도구를 제공하면 연구자는 [조사 범위](methods.md#arc-method-006)에 맞춰 검색과 원문 열람을 직접 수행할 수 있다. 실행 방식은 [역할 실행 안내](../DEVELOPMENT.md#역할-실행)를 따른다.

[Director](../content/prompts/director.md), [연구자](../content/prompts/researcher.md), [검토자](../content/prompts/research-reviewer.md)는 같은 연구실의 [설치 규칙](../content/install.md)을 사용한다.

### SYS-FRAME-011

시스템은 [공용 API](#arc-frame-009)와 CLI에서 역할별로 다음 실행에 전달할 지침 전문과 각 부분의 기본값 사용 여부를 보여 줘야 한다.

시작 지침, 역할 지침과 연구실 추가 지침을 구분한다. 지침을 가져오는 고정 명령도 함께 보여 준다. 연구 목적과 과제별 자료는 각 원본에서 읽는다.

### SYS-FRAME-012

시스템은 PI가 지정한 연구실과 역할에서 선택한 부분의 지침만 작성하거나 수정할 수 있게 해야 한다.

### SYS-FRAME-027

PI가 선택한 부분의 사용자 설정을 삭제하면 시스템은 그 부분만 기본값으로 복원해야 한다.

추가 지침의 기본값은 빈 내용이다.

### ARC-FRAME-013

역할 실행을 시작할 때 시스템은 그 시점의 [역할별 지침](#sys-frame-011)을 해당 실행이 끝날 때까지 유지해야 한다.

사용자가 수정한 부분은 기본 문구를 대체한다. 다음 실행부터 적용한다. 지침을 가져오는 고정 명령은 실행기가 관리한다.

### ARC-FRAME-022

에이전트를 실행할 때 시스템은 실행 계정의 개인 지침 파일이 [역할 지침](#arc-frame-013)에 자동으로 섞이지 않도록 해야 한다.

분리를 확인할 수 없으면 새 실행을 보류하고 연구 현황에 해결 방법을 표시한다. 개인 설정은 바꾸지 않는다.

### ARC-FRAME-014

시스템은 역할 지침을 변경해도 해당 역할의 실행 권한을 그대로 유지해야 한다.

지침 변경은 [연구실 설정](records.md#arc-store-011)에 속한다. 실제 도구와 접근 권한은 사용자가 실행 환경에 준비한다. [운영 매뉴얼](../content/personal-ai.md)에 설정 예시가 있다.

## 연구실 준비

### SYS-FRAME-004

시스템은 코딩 에이전트가 서버에 새 연구실의 로컬 Git 기준 저장소를 준비할 수 있는 [단일 설치 지시서](../content/install.md)를 제공해야 한다.

### ARC-FRAME-005

연구실을 열 때 시스템은 설치 지시서의 필수 구조를 갖춘 경우에만 연구 착수를 허용해야 한다.

설치 지시서가 연구실의 디렉터리와 기록 형식을 정의한다. [기록의 일관성](records.md)과 [연구 방법 선택](methods.md)은 별도 명세에서 다룬다.
