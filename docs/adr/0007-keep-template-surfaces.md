# 0007 템플릿의 다중 사용자 화면과 데모 에이전트 경로 유지

- 날짜 2026-11-26
- 상태 채택

## 맥락

pooka는 Vstorm 풀스택 AI 에이전트 템플릿에서 시작했다. 제품은 단일 사용자 데스크톱 앱이지만 저장소에는 템플릿의 JWT 다중 사용자 인증, 관리자·대리 로그인·평가 화면, 공개 데모 갤러리와 PydanticAI WebSocket 에이전트가 남아 있다. 일반 채팅은 [0002](0002-subscription-cli-chat.md)에 따라 구독 CLI로 실행하고, WebSocket 에이전트는 `AI_MODEL=demo`이고 `ENVIRONMENT`가 `local` 또는 `development`일 때만 열린다. 코드 정리 과정에서 이 경로를 지울지 결정해야 했다.

## 결정

- 다중 사용자 JWT 인증, 관리자 화면과 API, 공개 데모 갤러리를 유지한다. 데스크톱 탐색에서는 노출하지 않는다.
- PydanticAI 에이전트(`agents/assistant.py`, `services/agent_session.py`, `/ws/agent`)와 그 `PII_MODE`·OfficeCLI 도구 계약을 키 없는 데모와 평가용 경로로 유지한다. A2UI 카탈로그는 이 경로와 보호 문서 검토가 함께 쓴다. 제품의 일반 채팅과 보호 문서 실행은 이 경로에 의존하지 않는다.
- 백엔드 엔드포인트가 없는 템플릿 화면과 아무도 가져오지 않는 컴포넌트는 이 결정에 포함하지 않는다. 각각 코드 정리 대상으로 검토한다.

## 영향

- 두 마스킹 구현(`services/pii/`와 `protected_runtime/privacy.py`)이 함께 남는다. 데모 경로를 바꿀 때 [0004](0004-outbound-privacy-boundary.md)의 토큰·금고 규칙과 어긋나지 않는지 확인한다.
- `AGENTS.md`의 도구 계약은 데모 경로의 계약으로, A2UI 계약은 데모 경로와 문서 검토의 공용 계약으로 계속 유지한다.
- 관리자·데모 화면에 대한 보안 검토와 테스트는 데스크톱 기본 흐름과 별도로 유지한다.

[현재 경로 목록](../../plans/current-screens/routes.md) · [데모 모델 제한](../../AGENTS.md)
