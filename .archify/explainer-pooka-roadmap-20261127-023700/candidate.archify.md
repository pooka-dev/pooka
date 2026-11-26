# POOKA Phase 1·2 로드맵 {#pooka-roadmap}

POOKA는 예약을 기기에서 등록하고 실행한다. 보호 문서 검토와 긴 입력은 가명 처리 경계를 거친다. 단일 이미지의 영구 가림과 가명 치환을 확인했다.[](source:report)

- macOS에서 앱을 다시 시작한 뒤 놓친 예약을 확인하고 한 번 실행했다.[](source:report)
- XLSX 변경 초안은 매 회차 사용자가 승인한다. 원래 방에 요약과 상세 변경 링크를 남긴다.[](source:decisions)
- 긴 입력은 전체를 검사한 뒤 사용자가 확인한 한 구간을 보낸다.[](source:decisions)

@answer scope="2026-11-27 KST · 합성 자료와 로컬 제품 검증"
@meta locale=ko style=product
@source roadmap title="POOKA 프로젝트 로드맵" path=agent-work/roadmap.md
@source decisions title="Phase 1·2 결정 기록" path=agent-work/roadmap-decisions.md
@source report title="Phase 1·2 모듈 E2E 보고서" path=agent-work/2611-desktop-first/phase-1-2-e2e-report.md
@source checkpoints title="v1 진행 체크포인트" path=agent-work/2611-desktop-first/v1-checkpoints.md

## 로컬 예약은 어디서 확인하는가? {#schedule}

@workflow id=schedule-flow title="POOKA 로컬 예약"
| role frontend | 사용자 확인 |
| role backend | 로컬 실행 |
| role database | 회차 기록 |
| offer | 예약 제안 | frontend |
| confirm | 등록 확인 | frontend |
| wait | 회차 대기 | database |
| awake | 실행할 수 있나? | backend |
| recover | 복구 확인 | frontend |
| result | 결과 또는 중단 | database |
| offer > confirm | |
| confirm > wait | |
| wait > awake | |
| awake > result | 가동 중 | |
| awake > recover | 종료·절전 중 | |
| recover > result | 한 번 실행 | emphasis |

@steps id=schedule-reading
| registration | 등록 확인 | 같은 방의 제안을 반복 확인해도 규칙은 한 건이다. | schedule-flow | confirm |
| resume | 복구 확인 | 종료 중 놓친 회차를 규칙별로 묶는다. 다시 열면 화면에서 시작 여부를 고른다. | schedule-flow | recover |
| history | 결과 또는 중단 | 원래 방에서 결과를 연다. 중단된 회차에는 마지막 단계와 사유가 남는다. | schedule-flow | result |

## Phase 1에서 무엇을 검증했는가? {#phase-one}

| 모듈 | 제품에서 검증한 경로 | 열린 검증 |
| --- | --- | --- |
| 웹·로컬 예약 | 채팅에서 등록, 알림·자료 발췌·XLSX 수정 초안, 재시작 후 한 번 실행 | 실제 포털 로그인·재개, 방문 화면 보관 |
| 문서 보호 | MD·TXT·CSV·DOCX·XLSX·HWPX 가명 사본과 복원, HWPX에서 XLSX 승인과 복원 | 독립 정답 표본의 탐지 품질 |
| 최초·중간 입력 | 긴 입력의 전체 검사와 구간 미리보기, 고정 Claude Code의 같은 실행 질문·응답 | 실계정과 Windows, 확인 후 지원할 Codex 입력 |
| OS | 서명 전 arm64 앱 두 번 실행, 트레이·파일·예약 | 서명·공증한 macOS 설치본, Windows 8 GB 실기기 |

대표 시나리오와 태스크별 상태를 연결한다.[](source:roadmap)[](source:checkpoints)

## Phase 2에서 어디까지 확인했는가? {#phase-two}

| 검증 영역 | 현재 범위 |
| --- | --- |
| 영구 가림 | PNG·JPEG·WebP 단일 이미지의 픽셀을 지운다. 원본은 기기에 별도로 둔다. |
| AI 프롬프트 | 판독을 확인한 숨긴 값은 가명 치환자로 참조한다. 사본을 다시 읽을 수 없으면 발신용 결과 생성을 멈춘다. |
| 확장 공개 | 문서 내부 이미지, 여러 쪽 스캔, 독립 표본 품질, 100쪽 성능과 배포 조건을 확인한다. |

단일 합성 공지에서 번들 RapidOCR를 사용했다.[](source:report)

## 통합 검증은 어디에 기록했는가? {#verification}

@facts
| 백엔드 회귀 | 1,115개 통과 · 28개 건너뜀 |
| Vitest | 144개 통과 |
| Chromium 데스크톱 | 14개 통과 |
| Mobile Chrome | 대상 2개 통과 |
| 개발 평가 콘솔 | Chromium 4개 통과 |
| macOS 보호 실행 | 고정 Claude Code 실바이너리 5개 통과 |

태스크에 구현한 경로, 검증 시각, 남은 기준을 남겼다.[](source:report)[](source:checkpoints)
