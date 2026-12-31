# Open Research Factory

Open Research Factory는 AI와 함께 가설을 세우고 실험을 검토하는 오픈소스 프레임워크입니다. 각 연구실이 검토한 근거를 쌓아 다음 연구에 활용하도록 설계합니다.

**현재는 명세를 검토하고 있습니다.** 연구실 저장소를 초기화할 수 있습니다. Rust 서버와 연구 실행기, 웹 화면과 CLI는 아직 구현 전입니다.

## 새 연구실 준비

[설치 지시서 한 파일](content/install.md)을 코딩 에이전트에게 전달하고 새 저장소 이름과 로컬 경로를 알려 주세요. 에이전트가 새 GitHub 저장소를 만들고 빈 연구실을 구성하는 절차입니다. 실제 연구 데이터와 인증 정보는 이 프로젝트에 넣지 마세요.

- [제품 구성](spec/framework.md)에서 개발할 디렉터리와 시스템의 역할을 확인하세요.
- [개인 AI 운영 매뉴얼](content/personal-ai.md)에서 CLI 명령 여섯 개로 현황을 읽고, 연구에 기여하고, 운영을 조정하는 방법을 확인하세요.
- [Research Reviewer 지침](content/prompts/research-reviewer.md)에서 근거와 저장소를 검토하는 기준을 확인하세요.
- [Researcher 지침](content/prompts/researcher.md)에서 조사·재분석·실험을 고르는 방법을 확인하세요.

## 지금 살펴볼 내용

- [명세 작성 원칙](spec/spec%20rule.md)에서 요구사항 작성과 시험 결과 추적의 기준을 확인하세요.
- [결정 이력](spec/spec%20rule_meta.tsv)에서 각 규칙을 정한 이유와 연구 책임자(PI)의 실제 발언을 읽을 수 있습니다.
- [명세 색인](spec/index.md)에서 관심 있는 주제를 찾으세요.

## 참여하기

모호한 규칙이나 빠진 사용 사례가 있으면 [이슈](https://github.com/winehouse8/open-research-factory/issues)에 **관련 ID, 어떤 상황인지, 기대하는 결과**를 적어 주세요. 수정안은 풀 리퀘스트로 제안할 수 있습니다.

공개 예시에는 가상 데이터를 사용하세요. 연구실별 비공개 자료와 인증 정보는 각자의 환경에 보관하세요.

## 라이선스

이 프로젝트의 명세와 코드는 [MIT 라이선스](LICENSE)를 따릅니다.
