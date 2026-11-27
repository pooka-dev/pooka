---
id: 261125_018_subscription-cli-chat
date: 2026-11-25
task: subscription-cli-chat
epic: 2611-desktop-first
status: done
completed-at: 2026-11-25
started-at: 2026-11-25
related-code: [frontend/src/components/chat/chat-container.tsx, backend/app/services/protected_runtime/cli.py, desktop/main.cjs]
spec: [docs/specs/protected-runtime.md, docs/specs/desktop-runtime.md]
adr: docs/adr/0002-subscription-cli-chat.md
review: 2026-11-25 실행기·UI·권한 경계 교차 검토 후 응답 모델 확인 및 기존 채팅방 집계 회귀 반영
acceptance:
  - 일반 채팅을 설치하고 계정에 로그인한 Claude Code 또는 Codex로 실행한다
  - 두 대표 모델과 낮음·보통·높음 노력 수준을 지원하고 실행 조건을 확인한다
  - Gemini·Temperature 선택과 공급자 API 대체 호출을 제거하고 기존 대화·문서를 다시 연다
---

# 구독형 CLI 중심의 일반 채팅

## 최종 사양

일반 채팅은 로컬 CLI 계정으로 Claude Opus 5.5 또는 GPT-6.2 Astra를 실행한다. 노력 수준은 낮음·보통·높음이고 처음 열면 보통을 선택한다. 사용자의 전송 동의를 확인한 뒤 로컬에서 입력을 검사하고 응답을 복원한다. 최근 대화 포함을 선택하면 같은 방에서 완료한 CLI 대화 최대 세 턴(총 12,000자 이내)도 함께 검사한다. 완료된 턴만 SQLite에 저장하며 기존 방과 채팅 기록을 다시 열 수 있다.

## 예외 케이스

- 해당 CLI가 없거나 구독 로그인, 모델 또는 노력 수준이 지원되지 않으면 진단을 표시한다. 일반 채팅에서 API 키·구형 모델로 재시도하지 않는다.
- 앱은 첨부 원본을 일반 CLI에 열어 주지 않는다. CLI가 준비되지 않아도 방 작업의 문서 확인·직접 수정·승인과 다운로드를 쓸 수 있다. 기기 내 모델과 명시적으로 구성한 보호 문서 실행기는 이 경로에서 사용한다.
- 임의 모델 문자열이나 Temperature를 담은 CLI 요청은 검증 오류가 된다. 이전 SQLite 우선순위는 지원되는 항목만 사용하고, 공용 개발 에이전트 지시서는 기존 도구에서도 읽을 수 있다.

## 결정

GUI 앱에서 실행되는 CLI도 기존 사용자 구독을 사용한다. 제품 릴리스에 포함된 모델 ID를 확인한 뒤 요청을 보내고 실행 실패·전환을 사용자에게 알린다. 모델과 카탈로그 정책은 [ADR 0002](../../../docs/adr/0002-subscription-cli-chat.md)에 기록했다. 배포된 앱은 일반 채팅을 CLI로 고정한다. 명시적인 개발용 WebSocket 데모는 로컬 개발 환경에서만 제공한다.

## 검증

- 설치된 Codex에서 실제 모델 프롬프트 없이 ChatGPT 계정 유형, GPT-6.2 Astra 모델 목록과 세 노력 수준, 비어 있는 스레드 생성을 확인했다. 설치된 Claude Code 2.1.71로 2.1.280 이상 업데이트 안내를 확인했다. 구독 응답·사용량은 합성 CLI로 검증한 범위와 구분한다.
- 프런트엔드 단위 테스트 68개와 Chromium 시나리오 7개 통과. 새 방 생성, 이력, 권한 재확인, CLI 미설치와 로그인 오류, 문서·웹 작업을 확인했다. 타입 검사·프로덕션 빌드 통과. lint 오류 0개, 기존 경고 26개.
- Electron 단위 테스트 12개 통과, Windows 전용 1개 제외. 구조도 4개가 Archify 산출물·브라우저 검증을 통과했다. Markdown 링크와 Compose 구성도 확인했다.
- 선택 의존성을 설치한 백엔드 전체 검증 508개 통과·6개 제외. 별도 네이티브 실행에서 5개가 추가로 통과했고 실제 로컬 모델 1개는 실행하지 않았다. 일반 채팅은 실제 구독 프롬프트를 전송하지 않았다. Ruff 및 포맷 검사를 통과했다.
- 처음 만든 설치본의 실행 검사에서 개발 환경에만 있던 `httpx`가 빠진 것을 발견했다. 런타임 필수 의존성으로 이동하고 번들 Python이 사이드카를 직접 불러오는 빌드 검사를 추가했다. 재빌드한 Apple Silicon DMG에서 노력 수준 선택지·보통 기본값, 두 번의 앱 시작, 이전 방·첨부·승인 Excel 재열기를 확인했고 임시 볼륨을 분리했다. 최종 DMG SHA-256은 `044a4d6e27ddcbc0518de9732ccbb067fd41e262ed1ae80b4435faa5410b4333`이다. 개발자 서명과 Windows 설치본 검증은 포함하지 않았다.
