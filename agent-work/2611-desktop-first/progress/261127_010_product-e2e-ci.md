---
id: 261127_010_product-e2e-ci
date: 2026-11-27
task: product-e2e-ci
epic: 2611-desktop-first
status: progress
started-at: 2026-11-27
related-code: [.github/workflows/ci.yml, frontend/e2e/workbench.spec.ts]
spec: [docs/testing.md]
adr: 기존 로컬 런타임과 CI 지원 범위 적용
review: 2026-11-27 독립 검토에서 데이터 경로와 루프백 소켓 분리 확인
acceptance:
  - 일반 CI에서 별도 계정이나 키 없이 문서·예약 작업대 Chromium 시나리오를 실행한다
  - 고정된 의존성과 임시 SQLite 설정으로 실패를 재현할 수 있다
  - Python 배포 의존성 감사가 유효한 pip-audit 명령과 잠금 파일을 사용한다
links: [261127_007_desktop-first-use, 261127_008_document-commit-visibility]
---

# 소스 CI에서 제품 작업대 재현

## 목표

일반 CI가 임시 로컬 앱을 실행하고 배포 후보에서 확인한 문서·예약 작업대를 반복 검증하게 한다.

## 결정

| 선택지 | 선택과 이유 |
| --- | --- |
| 임시 SQLite·루프백 서버·Chromium으로 제품 작업대 E2E 실행 | **채택.** 네 가지 제품 시나리오는 합성 사용자와 문서를 스스로 준비한다. 실행기에 사용자의 실제 계정이 필요 없다. |
| 기존 전체 브라우저 조합과 템플릿 로그인 검증 사용 | 현재 CI에서는 서버가 떠 있지 않고 로그인 셋업에 별도 계정이 필요하다. 앱 관련 다중 브라우저 검증은 각 시나리오를 최신 화면과 맞춘 뒤 확장한다. |
| 패키지 스모크만 사용 | 배포 이미지 확인에는 적합하다. 프런트에서 보호 전송·별칭·예약 화면을 직접 확인하는 제품 검증은 소스 CI에서도 필요하다. |

## 최종 사양

일반 CI는 잠금 파일의 Node와 Python 의존성, 고정 kordoc, Chromium을 준비한다. 고유 폴더에 SQLite·미디어·문서 작업공간을 두고 FastAPI·Next.js를 루프백에서 실행한다. 준비 상태를 확인한 뒤 작업대 시나리오를 실행하고 자식 서버를 정리한다. 실패하면 두 서버 로그를 출력한다. Python 의존성 감사는 데스크톱 배포와 같은 두 옵션을 포함해 `uv.lock`에서 내보낸 해시 요구사항을 검사한다.

## 예외 케이스

정적 브라우저 테스트에 필요한 기존 로그인 설정과 추가 브라우저 매트릭스는 기본 워크플로의 제품 시나리오와 용도가 다르다. 제품 시나리오에서는 실행기 스트림을 합성 대역으로 사용하고 외부 계정과 API 키를 요구하지 않는다.

## 검증

- GitHub Actions YAML 파싱과 Bash 블록 구문 검사, `git diff --check` 통과.
- macOS에서 워크플로의 제품 E2E Bash 단계를 직접 실행해 임시 SQLite 마이그레이션, Next.js 빌드, Chromium 작업대 4개 통과를 확인했다. 셸 종료 뒤 두 루프백 포트가 닫혔다. Ubuntu Actions의 전체 CI 실행은 별도 확인한다.
- 잠금 파일에서 두 옵션을 포함한 요구사항을 내보낸 뒤 `pip-audit 2.10.1 --require-hashes --disable-pip`를 실행해 알려진 문제 0건을 확인했다.
