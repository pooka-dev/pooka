# PL-001 · Apple Silicon Mac 일반 공개

2026-11-27 KST · **공개 보류** · 첫 작업 [021 빈 프로필의 TXT 보호·복원](../../agent-work/2611-release-file-protection/pending/261127_021_first-file-protection.md)

사용자가 새 Mac에서 POOKA를 설치하고, 파일을 보호한 뒤 자기 계정으로 필요한 부분만 보내고, 놓친 포털 예약에서 돌아와 한글 근거가 있는 Excel 변경을 승인할 수 있을 때 공개한다. 개발용 DMG `3bcbe781`에서는 화면 설정·트레이 복귀·문서 승인·놓친 예약을 확인했다. 일반 공개용 서명·공증 후보와 그 후보의 최종 판정은 아직 없다. [미리보기 검증 기록](../../agent-work/2611-desktop-first/progress/261125_024_design-system.md#검증) · [PL-002 출고 기준과 기존 실측](../desktop-delivery/README.md)

## 일반 공개에서 거꾸로 본 순서

| 끝에서 거슬러 올라갈 때 | 이 단계에 필요한 결과 | 책임 작업 |
| --- | --- | --- |
| 일반 공개를 결정한다 | 동일한 DMG에서 네 에픽의 출시 기준이 충족되고, 처음 설치한 사용자가 포털 예약 → 로그인 재개 → 한글 공지 확인 → Excel 변경 전후 비교 → 승인 → 재기동 후 재열기 → 다음 회차의 기준본 확인을 끝낸다. 결정권자가 대상 버전과 공개 또는 보류 사유를 남긴다. | [030 최종 판정](../../agent-work/2611-release-macos/pending/261127_030_release-decision.md) |
| 배포물을 사용자 환경에서 검증한다 | Developer ID 서명·공증을 마친 후보로 파일 형식·실계정·물리 절전·실제 포털·문서·업데이트 복구 결과를 모은다. 후보가 바뀌면 이전 해시의 기록을 보존하고 새 해시에서 출시 근거를 다시 확보한다. | [027 후보 고정](../../agent-work/2611-release-macos/pending/261127_027_signed-candidate.md) · [028 문서](../../agent-work/2611-release-macos/pending/261127_028_document-acceptance.md) · [029 업데이트·복구](../../agent-work/2611-release-macos/pending/261127_029_update-recovery.md) |
| 사용자에게 약속할 동작을 만든다 | 보호 사본에서 원값을 제거하고 같은 방에서 복원한다. 모델이 이름과 연락처를 올바른 열에 돌려준다. 놓친 예약은 승인 후 한 번만 실행되며 중단된 경우에는 같은 방에 이유가 남는다. | [파일 보호 에픽](../../agent-work/2611-release-file-protection/README.md) · [AI 입출력 에픽](../../agent-work/2611-release-agent-io/README.md) · [예약 복구 에픽](../../agent-work/2611-release-schedule-recovery/README.md) |
| 오늘 시작한다 | 빈 프로필에서 합성 TXT 한 장의 보호·복원을 먼저 연다. 동시에 독립 한국어 표본의 정답과 합격선을 고정하고, 서명 권한·시험 계정·허용된 포털·절전 시험용 Mac을 준비한다. | [021 첫 파일](../../agent-work/2611-release-file-protection/pending/261127_021_first-file-protection.md) · [022 형식별 평가](../../agent-work/2611-release-file-protection/pending/261127_022_format-qualification.md) · [실계정 준비](../../agent-work/manual-task/261126_012_native-cli-round-trip.md) |

## 에픽별 착수와 인계

| 우선순위 · 에픽 | 지금 할 수 있는 일 | 다음 에픽에 넘길 근거 |
| --- | --- | --- |
| **1 · [파일 보호](../../agent-work/2611-release-file-protection/README.md)** | **021**부터 진행한다. **022**의 독립 표본·정답·평가기준 준비는 병행한다. | TXT·Markdown·CSV·DOCX·XLSX·HWPX 각각 정상 파일을 보호·재검사·복원한 기록과 유형별 누락·과탐·정상 차단 결과. 허용 사본·발신의 대상 원값 잔여 0건과 차단·취소 시 발신 0건. |
| **2 · [AI 입출력](../../agent-work/2611-release-agent-io/README.md)** | [023](../../agent-work/2611-release-agent-io/pending/261127_023_cli-answer-semantics.md)에서 표 변환과 이름·연락처 혼동을 재현한다. 로그인한 시험 계정을 준비한다. | 023과 027을 거쳐 [024](../../agent-work/2611-release-agent-io/pending/261127_024_cli-release-roundtrip.md)에서 지원할 CLI·버전별 실계정 발신·복원·저장·중단 결과. |
| **3 · [예약·포털 복구](../../agent-work/2611-release-schedule-recovery/README.md)** | 실기기에서 놓칠 회차, 로그인 만료를 재현할 시험 포털 및 같은 방의 결과를 준비한다. | 027의 후보에서 [025 실제 절전](../../agent-work/2611-release-schedule-recovery/pending/261127_025_sleep-recovery.md)과 [026 포털 재개](../../agent-work/2611-release-schedule-recovery/pending/261127_026_portal-resume.md)를 각각 확인. 선택 전 실행 0건, 승인한 회차 1건, 중단 단계·사유를 재조회한다. 예약 날짜·동의 범위가 바뀌면 새 동의 전 외부 요약은 0건이다. |
| **4 · [Mac 설치·문서·최종 판정](../../agent-work/2611-release-macos/README.md)** | **027**의 인증서·공증·클린 설치 환경을 첫날부터 준비한다. 시험할 수정 사항을 담은 후보의 커밋과 SHA-256을 고정한다. | **028**의 한글 근거·Word 생성·보호 문서 발신 동의·Excel 변경 승인과 **029**의 빈 Mac 설치·업데이트·실패 복구를 같은 후보에서 확인한다. **030**이 021–029의 근거와 대표 업무를 종합한다. |

022의 품질 판정 전에 공개할 형식·개인정보 유형·합격선을 확정한다. 여섯 형식을 일반 공개 범위로 계획한다. 일부만 시험 공개하기로 결정하면 범위·근거·앱의 활성화 상태·다운로드 안내를 함께 바꾸고 그 범위로 판정한다. 미지원 CLI의 실행 중 추가 입력도 같은 방식으로 표시한다. [지원 범위 결정](../desktop-delivery/README.md#출고-전에-확정할-범위)

## 결과를 기록할 곳

구현과 수정은 각 에픽이 연결한 기존 모듈 태스크에서 진행한다. 021–030에는 해당 사용자 결과의 검증 일시(KST), 후보 커밋·DMG SHA-256, OS·CLI·모델 등 적용 환경, 기대값과 관찰값, 증거 경로, 판정·남은 일을 기록한다. 합성 실행·실계정·실기기·서명 후보 중 어떤 환경에서 얻은 결과인지 명시한다. 결과가 빠졌거나 기준에 미달하면 030에 보류 사유와 다시 확인할 작업을 연결한다.

착수·검증·완료 때 태스크의 상태와 에픽 표를 함께 갱신한다. 후보가 정해지거나 판정이 바뀌면 030의 판정 이력에 근거를 남긴다. 공개 상태·기준일은 이 계획과 [계획 목록](../README.md), [PL-002 출고 기준](../desktop-delivery/README.md), [v1 체크포인트](../../agent-work/2611-desktop-first/v1-checkpoints.md)에 함께 갱신하고 [HTML 작업표](../reports/work-table.html)와 [출고 보고서](../reports/release-plan.html)를 재생성한다. [기록 규칙](../../agent-work/README.md#진행과-출고) · [보고서 생성 방법](../reports/README.md#프로젝트-기록으로-재생성)

## 후속 공개

- **한국어 이미지 보호**는 독립 한국어 표본에서 민감 글자 재현율 99% 이상과 가림 후 픽셀·메타데이터의 대상 원값 잔여 0건을 확인한 뒤 판정한다. [이미지 보호 태스크](../../agent-work/2611-desktop-first/progress/261127_015_image-prompt-masking.md)
- **Windows**는 8 GB 실기기에서 NSIS 설치·업데이트·절전 복구를 확인하고, 트레이 유휴 300 MB 이하·문서 보호 피크 700 MB 이하 목표를 실측한다. [Windows 출고 태스크](../../agent-work/2611-desktop-first/pending/261126_005_windows-desktop-release.md)
