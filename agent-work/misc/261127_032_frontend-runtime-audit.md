---
id: "261127_032"
date: "2026-11-27"
task: "frontend-runtime-audit"
epic: "2611-desktop-first"
status: pending
related-code: ["frontend/package.json", "frontend/package-lock.json"]
spec: []
adr: pending
review: pending
acceptance: []
links: []
---

# 프런트엔드 운영 의존성 보안 점검

## 목표

공개 후보에 포함되는 프런트엔드 잠금 파일의 보안 경고를 조사하고 문서 카드 및 한국어·영어 경로의 회귀를 확인한다.

## 관찰

2026-11-27 통합 작업에서 `npm audit --omit=dev --prefix frontend`는 높은 심각도 항목 4개와 중간 심각도 항목 1개를 보고했다. 항목은 `@a2ui/markdown-it`, `@a2ui/react`, `@a2ui/web_core`, `zod`, `next-intl`이다. 감사 결과가 제안하는 A2UI 하향과 next-intl 메이저 변경은 각각 호환성 확인이 필요하다.

## 완료 조건

- [ ] 잠금 파일에서 실제 의존 경로와 패치 지원 버전을 확인한다.
- [ ] 적용 가능한 변경을 개별 검증하고 잠금 파일을 기록한다. A2UI 문서 카드와 한·영 라우팅, 데스크톱 문서 작업을 다시 실행한다.
- [ ] 같은 잠금 파일로 운영 의존성 감사를 다시 실행하고 남은 결과를 제품의 입력 경계 및 대응과 함께 기록한다.
