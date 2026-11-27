---
id: 261127_002_release-bundle-audit
date: 2026-11-27
task: release-bundle-audit
epic: 2611-desktop-first
status: done
started-at: 2026-11-27
completed-at: 2026-11-27
related-code: [desktop/stage.cjs, frontend/package.json, frontend/package-lock.json, .github/workflows/desktop-package.yml]
spec: [docs/specs/desktop-runtime.md]
adr: 기존 로컬 런타임과 배포 결정 적용
review: 2026-11-27 독립 검토에서 스테이지 경로와 패키지 구성, 워크플로 구문 확인
acceptance:
  - 배포 후보에서 문서 실행에 필요 없는 pip와 별도 재배포 조건이 있는 Archify 번들 자산을 제외한다
  - 호환되는 런타임 패치로 감사 결과를 개선하고 남은 권고와 실제 후보 포함 여부를 기록한다
  - 새 후보 이미지에서 첫 실행과 문서 회귀를 다시 검증한다
links: [261125_004_macos-desktop-release, 261125_009_local-archify-mcp]
---

# 첫 릴리즈 번들 의존성과 재배포 구성

## 목표

배포 후보에 필요한 실행기와 자료만 포함하고, 사용하지 않는 설치 도구와 라이선스 확인이 남은 자산의 포함을 피한다. 잠금 파일의 감사 결과와 설치본에서 확인한 내용을 기록한다.

## 범위

- Next.js가 번들로 추적하는 PostCSS와 앱이 사용하는 AG-UI의 호환 패치를 검증한다. A2UI의 Zod 전환, Next.js 메이저 전환, 개발 테스트 러너 전환은 남은 권고와 함께 범위를 기록한다.
- 스테이징에서 Python 패키지 설치 도구를 제외한다. 릴리즈 후보 워크플로에서는 별도 재배포 조건을 확인 중인 Archify 런타임을 번들에서 제외하는 빌드를 사용한다. [서드파티 고지](../../../THIRD_PARTY_NOTICES.md)

## 완료 조건

- [x] 새로운 DMG 안에 설정에 따라 제외한 런타임과 자산이 없고 고지 파일이 있다.
- [x] 프런트 빌드·단위 테스트·작업대 E2E와 마운트한 DMG 스모크가 통과한다.
- [x] 변경 전후 감사 결과와 추가 작업을 기록한다.

## 최종 사양

- Next.js 15.5.29가 추적하는 PostCSS를 8.5.33으로 해석하도록 npm 오버라이드를 적용했다. AG-UI는 1.0.5를 사용한다.
- 번들에 들어갈 Python 의존성을 uv로 설치한 뒤 스테이지의 pip 모듈과 명령, ensurepip를 제거한다. 패키지에 남을 Python 경로가 스테이지 안에 있는지 먼저 확인한다.
- `POOKA_DESKTOP_BUNDLE_ARCHIFY=0`으로 빌드하면 Archify 실행 파일과 번들 자산을 복사하지 않는다. 패키지 워크플로는 이 값을 설정한다. OfficeCLI, kordoc, Python·Node와 고지 파일을 포함한다. [설치 사양](../../../docs/specs/desktop-runtime.md)

## 예외 케이스

- 운영 의존성 감사에는 A2UI와 호환 피어가 사용하는 Zod 3의 전이 권고 및 next-intl 권고가 남는다. Zod 권고의 수정 버전은 4.6.6부터이며 최신 A2UI의 선언은 3.x다. next-intl 권고의 조건에 해당하는 미들웨어 설정과 실험적 메시지 사전 컴파일 사용은 현재 소스에서 확인되지 않았다. [Zod 권고](https://github.com/advisories/GHSA-mrhx-c7xc-m3w5) · [next-intl 미들웨어 권고](https://github.com/advisories/GHSA-8f24-v5vv-gm5j) · [메시지 카탈로그 권고](https://github.com/advisories/GHSA-4c35-wcg5-mm9h)
- 개발용 전체 감사의 critical 4건은 Vitest 계열이다. 실제 standalone에는 Vitest, Vite, tinypool과 electron-builder가 포함되지 않았다. 패키징 도구의 minimatch 권고와 테스트 러너 업데이트는 별도로 검증한다.

## 결정

- 첫 공개 후보에서 Archify 런타임을 제외하는 구성을 사용한다. 프로그램 사용에 필요한 라이선스 고지와 소스에서 쓰는 스킬 관련 문서는 계속 포함한다. 재배포 조건을 확인한 런타임 범위가 정해지면 [009 Archify](../progress/261125_009_local-archify-mcp.md)에서 다이어그램 도구 포함 여부를 다시 검토한다.
- A2UI 다운그레이드, Zod 전환과 Next.js 메이저 전환에는 기존 카탈로그와 런타임의 호환성 검증이 필요하다. 이번에는 검증 가능한 AG-UI와 PostCSS 범위만 변경했다.

## 검증

- `npm --prefix frontend ci`, 프런트 타입 검사와 관련 Vitest 29개 통과. 설치 트리에서 Next.js가 PostCSS 8.5.33을 사용하는 것을 확인했다.
- `npm audit --omit=dev`에서 프런트 10건(높음 8, 보통 2) → 5건(높음 4, 보통 1). 전체는 21건 → 16건. desktop과 kordoc의 운영 의존성 감사 0건. `pip-audit`에서 기존 스테이지의 pip 25.3에 고유 권고 5건을 확인했고, 변경한 스테이지와 배포용 잠금 요구사항 감사는 알려진 문제 0건을 보고했다.
- 독립 정적 검토에서 다이어그램 도구가 누락된 런타임을 다른 경로에서 활성화하지 않는 것과 스테이지 내부의 Python 경로 검사를 확인했다. 실제 DMG를 마운트해 고지, Archify 경로와 pip·ensurepip 모듈의 부재를 확인하고 스모크를 통과했다. 패키징한 standalone의 PostCSS 버전은 8.5.33이다. [004 설치 후보 검증](../progress/261125_004_macos-desktop-release.md)
- Windows 스테이지는 실제 워크플로 실행으로 확인한다.
