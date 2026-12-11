# 기획 작업 기록

기획 작업 하나에 문제, 범위, 수용 기준, 근거, 미정 항목과 단계별 체크포인트를 기록한다. 개발 작업은 [agent-work](../agent-work/README.md)에서 관리하고, 이 폴더에는 구현 전에 무엇을 왜 만들지 정한 기록을 둔다. 기획이 끝나면 수용 기준을 agent-work 작업으로 넘긴다.

## 자료와 우선순위

| 위치 | 내용 | 쓰는 법 |
| --- | --- | --- |
| [`decisions/decision-log.md`](decisions/decision-log.md) | 확정한 결정과 미정 항목 (`PD-NN`) | 가장 먼저 읽고 가장 우선해서 따른다. |
| 확정 정책 (아래 표) | 현재 사양, ADR, 제품 기획서 | 결정 기록 다음으로 따른다. |
| [`inputs/`](inputs/README.md) | 원본 자료: VOC, 인터뷰, 지표, 요청, 경쟁 조사 | 배경과 근거로 쓴다. 고치지 않는다. |
| 기획 작업 파일 | AI 초안과 진행 기록 | 다른 문서의 근거로 쓰지 않는다. |
| [`_templates/`](_templates/) | 기획 작업, 브리프, 사람 작업, 에픽 양식 | 새 문서는 이 양식으로만 만든다. |

내용이 서로 다르면 `decisions/` > 확정 정책 > `inputs/` 순으로 따르고, 충돌 자체를 미정 항목으로 남긴다.

### 이 저장소의 확정 정책

<!-- repo-sources:start -->
| 경로 | 내용 |
| --- | --- |
| `docs/product-plan.md` | 제품 목표와 우선순위 기준 |
| `docs/specs/` | 현재 사양 (design-system.md 포함) |
| `docs/adr/` | 결정 기록(ADR) |
| `docs/plans/` | 기존 기능 기획 |
| `agent-work/decisions-pending.md` | 기존 사용자 결정 (D 번호). 기획 결정은 PD 번호로 따로 적는다. |
<!-- repo-sources:end -->

## 폴더 구조

| 경로 | 역할 |
| --- | --- |
| `<YYMM>-<slug>/` | 함께 진행하는 기획 묶음. [에픽 양식](_templates/epic.md)을 `README.md`로, 필요하면 [브리프 양식](_templates/brief.md)을 `brief.md`로 복사한다. |
| `misc/` | 에픽에 속하지 않는 단발 기획 |
| `manual-task/` | 사람이 직접 해야 하는 일: 사용자 인터뷰, 이해관계자 합의, 결정 승인, 실사용 관찰, 외부 콘솔 지표 조회 |
| `inputs/` | 원본 자료 |
| `decisions/` | 결정 기록 |
| `archive/` | 종료한 에픽 |
| `_templates/` | 양식 |

필요한 상태 폴더(`pending/`, `progress/`, `done/`, `drop/`)는 처음 사용할 때 만든다.

## 작업 생성과 상태 이동

1. [기획 작업 양식](_templates/plan-task.md)을 에픽 또는 `misc`의 `pending/YYMMDD_PNN_<slug>.md`로 복사하고 `{{…}}` 값을 채운다. 새 기능이면 `type: new`, 기존 동작을 바꾸면 `type: change`. `PNN`은 그날 이 폴더에서 쓰지 않은 두 자리 순번이다(`P01`). agent-work의 `NNN`과 겹치지 않게 `P`를 붙인다. 파일명에서 `.md`를 뺀 값과 `id`를 맞춘다.
2. 착수하면 `progress/`로 옮기고 `status: progress`로 바꾼다.
3. 초안이 끝나면 `status: review`로 바꾸고 [spec-review](../.claude/skills/spec-review/SKILL.md)로 독립 검토를 받는다. 파일은 `progress/`에 둔다.
4. [plan-ship](../.claude/skills/plan-ship/SKILL.md) 절차를 통과하면 agent-work 작업을 만들고 `handoff`에 그 ID를 적은 뒤 `done/`으로 옮긴다. `status: done`, `completed-at`을 기록한다.
5. 폐기하는 기획은 `drop/`으로 옮기고 `status: drop`, `drop-reason`을 기록한다.

## 스킬

요청을 받으면 [plan-mode](../.claude/skills/plan-mode/SKILL.md)가 플레이북을 골라 아래 스킬로 보낸다.

| 스킬 | 하는 일 |
| --- | --- |
| [plan-mode](../.claude/skills/plan-mode/SKILL.md) | 시작점. 요청을 플레이북(탐색, 새 기능, 기존 동작 변경, 화면·흐름, 문구, 지표·이벤트, 조사, 사람 작업, 이어받기)에 맞춘다 |
| [plan-brief](../.claude/skills/plan-brief/SKILL.md) | 문제, 대상, 왜 지금, 성공 기준을 한두 쪽 브리프로 |
| [spec-write](../.claude/skills/spec-write/SKILL.md) | 요구사항과 시나리오로 기획 문서 작성 |
| [plan-clarify](../.claude/skills/plan-clarify/SKILL.md) | 빈칸을 범주별로 훑고 최대 5개 질문, 답은 결정 기록에 |
| [plan-unslop](../.claude/skills/plan-unslop/SKILL.md) | AI 문체 정리 |
| [spec-review](../.claude/skills/spec-review/SKILL.md) | 새 컨텍스트의 독립 검토, 지적만 |
| [plan-analyze](../.claude/skills/plan-analyze/SKILL.md) | 기획, 결정 기록, 사양, 개발 작업 사이 어긋남 보고 (읽기만) |
| [plan-ship](../.claude/skills/plan-ship/SKILL.md) | 검사 통과 뒤 agent-work 개발 작업 생성 |
| [plan-status](../.claude/skills/plan-status/SKILL.md) | 현황, 멈추기, 이어받기 |

## 수용 기준 형식

요구사항마다 `[추가]·[변경]·[삭제]`를 붙이고 `- 결과:`가 있는 시나리오를 하나 이상 쓴다. `[변경]`은 `- 현재 사양:`, `[삭제]`는 `- 이유:`와 `- 전환:`이 필요하다. 자세한 규칙은 [요구사항 형식](../.claude/skills/spec-write/references/requirement-format.md).

## 사람이 정할 것과 AI가 정해도 되는 것

| 사람이 정한다 | AI가 정해도 된다 |
| --- | --- |
| 범위와 우선순위, 일정 | 문서 구조, 섹션 순서, 표현 |
| 정책, 권한, 요금, 개인정보·보안 경계 | 기존 사양·결정에서 바로 도출되는 세부 |
| 사용자에게 보이는 핵심 문구와 톤 | 예시 값(합성 값만) |
| 확정 정책·결정 기록과 다른 내용 | 체크포인트 쪼개기, 작업 파일 정리 |

- 근거가 없는 내용은 지어내지 않고 `[미정 PD-NN]`으로 빈칸을 남긴다.
- 미정 항목은 [결정 기록](decisions/decision-log.md)에 `[미정]`으로 등록한다. 질문, 선택지, 영향, 차단 여부, 결정할 사람을 적는다.
- 미정은 범위나 구현을 바꾸는 것만 등록한다. 한 작업의 미정이 다섯 개를 넘으면 범위를 나누자고 제안한다.
- 사람이 답하면 결정 기록을 `[확정]`으로 옮기고 이유, 날짜, 결정한 사람을 적은 뒤 작업 파일을 고친다.
- AI가 정한 것은 `## 변경 기록`에 남긴다.

## 체크포인트와 검사

체크포인트 형식은 agent-work와 같다. 확인을 마친 항목을 `[x]`로 바꾸고 바로 아래에 `  - 근거: 확인한 자료나 결정`을 적는다.

```sh
sh plan-work/checkpoint.sh <plan.md>          # 체크포인트 형식과 진행도
sh plan-work/plan-check.sh <plan.md>          # 양식, 남은 {{…}}, PD 번호 확인
sh plan-work/plan-check.sh --ready <plan.md>  # 넘기기 전 검사
sh plan-work/plan-status.sh [--all]           # 진행 중 기획, 사람 작업, 남은 미정
```

`plan-check.sh`가 보는 것: 머리말의 `id`·`status`·`type`, 필수 섹션, 채우지 않은 `{{…}}`, 본문의 `PD-NN`이 결정 기록에 있는지, 요구사항 표기와 시나리오 `- 결과:`, `[변경]`·`[삭제]`의 필수 줄. `--ready`는 여기에 모든 체크포인트 완료, `review: passed`, 수용 기준 1개 이상, 성공 기준, `(차단)` 미정 항목 없음을 더해 확인한다. 통과해야 다음 단계로 넘어간다.

## 변경 통제

1. 피드백을 반영하기 전에 변경 목록(위치, 바꿀 내용, 이유)을 먼저 보여주고 확인을 받는다.
2. 요청받은 부분만 고친다. 반영하면 `## 변경 기록`에 날짜, 위치, 내용, 요청한 사람을 적는다.
3. 범위 밖 개선 제안은 문서에 넣지 않고 대화로 따로 알린다.

## 사람 작업

사람이 직접 해야 하는 일은 [수동 작업 양식](_templates/manual-task.md)을 `manual-task/`에 복사한다. 파일 위치는 그대로 두고 `pending`, `in-progress`, `done` 순으로 바꾼다. 결과는 같은 체크포인트 형식으로 적고, 결정은 결정 기록에, 원본 자료는 `inputs/`에 옮긴다.

## 문제를 고치기 전에: I, O, R

| 원인 | 고칠 곳 |
| --- | --- |
| 자료(Input)가 틀렸거나 없다 | `decisions/`, 확정 정책, `inputs/` |
| 이번 결과(Output)만 어긋났다 | 이번 작업 파일만 고친다. 스킬은 그대로 둔다. |
| 규칙(Rule)이 두 번 이상 같은 문제를 만든다 | 스킬이나 이 README를 고친다. |

출고 절차는 [plan-ship](../.claude/skills/plan-ship/SKILL.md)을 따른다.
