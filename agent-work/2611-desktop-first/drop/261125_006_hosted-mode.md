---
id: 261125_006_hosted-mode
date: 2026-11-25
task: hosted-mode
epic: 2611-desktop-first
status: drop
drop-reason: 제품 배포를 사용자 기기의 로컬 전용 앱으로 확정하여 독립 호스팅 계획을 종료한다.
related-code:
  - docker-compose.prod.yml
  - backend/Dockerfile
  - frontend/Dockerfile
  - backend/app/core/config.py
  - backend/app/agents/assistant.py
  - backend/app/api/routes/v1
  - frontend/src/components/chat/tool-results/web-search.tsx
  - frontend/src/lib/chat-sources.ts
spec: []
adr: docs/adr/0001-local-only-runtime.md
review: pending
acceptance:
  - 서버에서 기존 웹 기능을 데스크톱 설치 없이 배포한다
  - 공개 웹 검색 결과와 원문 출처를 채팅과 문서에서 확인한다
  - 웹의 인증·대화·첨부·다운로드 권한과 PostgreSQL 경로를 검증한다
  - 데스크톱과 호스팅 환경의 모델 및 파일 저장 위치를 문서화한다
links: [261125_002_sqlite-desktop-storage, 261125_003_local-pii-and-model-routing, 261125_004_macos-desktop-release]
---

# 독립 호스팅 웹 배포와 공개 검색

## 폐기 기록

독립 호스팅 계획을 종료한다. 공개 자료 검색과 출처 인용은 기기에서 시작하는 [005 로컬 브라우저 작업](../progress/261125_005_desktop-browser.md)으로 옮겼다. [로컬 전용 배포 결정](../../../docs/adr/0001-local-only-runtime.md)

아래 항목은 검토 당시의 계획이다.

## 목표

공통 Next.js·FastAPI와 에이전트 도구를 활용해 서버 기반 웹 서비스를 제공한다. 공개 웹 검색과 출처 인용은 설치 없이 작동하는 첫 배포 기능이다. 실행 환경별로 DB, 작업공간과 모델 위치를 명시하고 웹에서 계정별 권한을 유지한다.

## 범위

- 호스팅 설정, HTTPS 진입점, PostgreSQL, 파일 저장 및 보존 방법과 관리 절차를 정한다.
- FastAPI에서 공개 검색 도구를 제공한다. 검색 결과의 제목과 원문 URL을 공통 형식으로 반환해 기존 검색 카드와 출처 처리를 재사용하고, 검색어가 외부로 전송되기 전에 해당 전송 정책을 적용한다.
- 로그인으로 접근할 수 없는 결과는 원문 링크와 접근 상태를 표시한다. 사용자가 접근 권한이 있는 자료를 웹 작업에 첨부해 이어갈 수 있게 한다.
- 앱과 문서 도구는 공통 구현을 사용한다. 데스크톱 장치의 파일과 계정 세션을 웹에서 사용하는 경우는 별도 기기 연동 작업으로 둔다.
- 웹에서 사용할 모델과 개인정보 처리 위치를 명시하고 문서 처리 흐름을 검증한다.

## Acceptance

- [ ] 웹에서 로그인·채팅·WebSocket 스트리밍이 동작한다. HWP/HWPX를 올리고 변환 결과를 확인하며 파일을 내려받을 수 있다.
- [ ] 배포된 백엔드에서 선택한 모델로 요청하고 응답을 받는다. 현재 Compose의 내부 네트워크와 운영 환경에서 허용할 외부 연결을 확인한다.
- [ ] 데스크톱 앱과 ego-lite가 없는 환경에서 공개 검색을 실행해 결과의 출처를 열고 생성 문서에서도 원문 URL을 확인한다.
- [ ] 검색 실패와 로그인 제한을 구분해 표시하고, 제한된 원문을 읽은 것처럼 인용하지 않는다.
- [ ] 계정별 파일 접근이 분리되고, PostgreSQL 데이터와 작업공간은 서비스 재시작 후에도 남는다.
- [ ] 사용자가 PC 앱을 설치하지 않은 환경에서 웹 기능을 사용할 수 있다. 웹과 데스크톱의 실행·저장·전송 범위를 문서에서 확인할 수 있다.

## 체크리스트

- [ ] 서버에서 사용할 설정과 저장·복구 절차를 기록한다.
- [ ] 배포 이미지와 브라우저부터 API·DB까지의 동작을 검증한다.
