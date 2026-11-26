# 0003 로컬 업무 제어와 교체 가능한 에이전트 런타임

- 날짜 2026-11-25
- 상태 제안 · CLI 신호 처리와 세션 보기, 단계 계약 패키지 구현. 로그인한 두 CLI의 실제 왕복 검증과 `AgentRequest`·`AgentEvent`·`AgentResult` 등 공통 계약 타입은 구현 전
- 갱신 2026-11-26
- 제품명 **pooka · Privacy-Oriented Orchestration for Knowledge Agents**

## 맥락과 선택

사용자가 Claude Code에서 Codex로 바꿔도 거래처 공지의 출처, 예약 시간, 검토 중인 Excel 초안은 같은 방에 남아야 한다. 모델 호출을 감싸는 인터페이스만으로는 실행기가 어떤 파일을 읽는지, 세션을 어디에 보관하는지, 중단한 도구 작업이 계속되는지를 표현하기 어렵다.

모델 어댑터는 추론 요청과 응답을 연결한다. **에이전트 런타임 어댑터**는 에이전트의 실행 환경, 세션, 도구 요청, 이벤트, 중단과 재개를 다룬다. pooka는 사용자 기기에서 두 경계를 연결한다. 제품 배포와 저장은 Electron, 루프백 API, SQLite와 로컬 파일을 기준으로 유지한다. [로컬 전용 배포 결정](0001-local-only-runtime.md) · [기본 채팅 실행기 결정](0002-subscription-cli-chat.md)

## 업무의 완료를 누가 결정하는가

| 상황 | pooka의 업무 루프(Outer Loop) | 실행기의 추론 루프(Inner Loop) |
| --- | --- | --- |
| “이걸 매주 월요일 9시에 확인해줘” | 직전 업무와 반복 시각을 사용자에게 보여주고, 확정된 예약과 회차를 방에 연결한다. | 요청의 의미를 해석해 작업과 시간을 제안할 수 있다. |
| 포털의 납품일이 달라짐 | 허용한 출처를 읽고 로그인 인계와 복귀를 처리한다. 근거와 필요한 문맥을 고른 후 PII 검사와 전송 정책을 적용한다. | 전달받은 문맥에서 날짜를 비교하고 필요하면 허용된 도구를 요청한다. 지원하는 실행기는 이 범위에서 다음 추론 단계와 문맥 압축을 결정한다. |
| Excel 셀 변경을 제안함 | 원문 근거, 셀 주소, 기준 버전과 결과 형식을 검증한다. 승인 후 사본을 확정하고 이전 버전을 보존한다. | 셀 변경안 또는 오류를 반환하고 자기 실행을 종료한다. |

따라서 실행기의 완료 이벤트를 받아도 문서는 **승인 대기**일 수 있다. 재개할 때도 pooka의 업무 회차와 공급자의 세션을 따로 식별한다. 위의 채팅 예약 경로는 [설계 시안](../../plans/schedule/create.md)이며, 실제 웹 예약·문서 승인 동작은 [데스크톱 사양](../specs/desktop-runtime.md)과 [문서 사양](../specs/document-review.md)에 있다.

## 제안하는 공통 계약

아래 이름은 계약의 개념이다. 기존 코드의 `AgentSession`은 데모용 WebSocket 대화와 PydanticAI 스트림을 다루므로([0007](0007-keep-template-surfaces.md)), 이 계약을 코드로 옮길 때는 `RuntimeSession`처럼 다른 이름을 쓴다. [기존 대화 세션](../../backend/app/services/agent_session.py)

| 계약 | 어댑터와 pooka가 주고받는 내용 |
| --- | --- |
| `RuntimeCapabilities` | 추론·도구의 실행 위치, 파일·네트워크 접근, 전송처, 세션 보관·삭제 조건, 취소·재개 지원 여부와 그 확인 근거. 미확인 조건은 구분해 기록한다. |
| `ExecutionPolicy` | 해당 방·작업이 허용한 문맥과 도구, 발신 동의의 대상과 유효 범위, 보관 조건, 시간·비용 한도. 필수 조건을 확인할 수 없는 실행기로 보호 문서를 보내지 않는다. |
| `AgentRequest` | 업무 목표, 방·작업·회차 ID, 정책을 통과한 문맥, 근거 참조, 기대하는 결과 형식. 원본 파일 경로와 토큰 대응표는 기기에 둔다. |
| `AgentSession` | pooka의 실행 ID와 어댑터의 세션 참조, 재개 가능 상태. 실행기를 바꾸면 기존 공급자의 세션 참조를 새 실행기에 넘기지 않는다. |
| `AgentEvent` | 텍스트, 도구 요청, 승인 요청, 중단, 오류, 종료를 실행 ID에 연결한다. 도구 요청을 받으면 로컬 정책을 검사한 뒤 수행 여부를 정한다. |
| `AgentResult` | 구조화된 변경안, 원문 근거와 산출물 참조, 종료 사유. pooka가 검증·복원하고 업무의 다음 상태를 결정한다. |

어댑터는 `capabilities()`로 기능을 알리고, 허용된 요청에 대해 `start(request)`와 `stream(session)`을 제공한다. `cancel(session)`은 중단 처리가 끝났는지 구분한다. `resume(session, context)`은 지원하는 실행기에서만 호출한다. 중단 결과가 불명확하면 회차를 보류하고, 안전한 재개나 사용자 확인을 거친 새 실행으로 이어간다.

첫 범위는 앱이 시작한 로컬 CLI 프로세스의 왕복이다. pooka가 실행·시도 ID를 부여하고 Claude Code의 스트림 출력과 Codex App Server의 표준 입출력을 어댑터에서 정규화한다. 표준 출력에서 진행·성공·실패를 판단하고, 로컬 프로세스가 종료된 것을 확인한 뒤 취소 상태를 기록한다. SQLite 기록과 산출물 검증·승인은 앱에서 확정한다. 라이브러리 호출과 실행 조정은 단일 로컬 백엔드에서 이루어진다.

실행 중 출력은 사용자에게 읽기 전용 피드로 보여 준다. 지금은 `session_view.py`가 시도별 상태와 응답 텍스트 줄을 기록하며, 공통 `AgentEvent` 타입은 아직 없다. 시도마다 FastAPI 메모리에 제한된 버퍼를 두고, 인증·개인정보·보낸 텍스트를 가린 줄만 루프백 NDJSON으로 보낸다. 구독을 열거나 끊어도 실행·발신·저장 횟수는 바뀌지 않는다. [CLI 세션 보기 사양](../specs/protected-runtime.md#실행-중-cli-세션-보기)

### 단계 계약 패키지

단계별 요청·결과 타입, 오류 코드, 016 문서 DTO와 JSON Schema 스냅샷은 `backend/pipeline/contracts/`에 둔다. 이 패키지는 FastAPI·SQLAlchemy·`app` 없이 import되며 제품의 `app/schemas/documents.py`가 같은 객체를 다시 내보낸다. wheel 패키지 목록, 데스크톱 `stage.cjs` 복사 목록과 CI 커버리지 대상에 `pipeline`을 함께 둔다. 단계 구현은 공통 타입과 주입된 인터페이스만 사용하고, FastAPI·DB 세션·앱 설정과의 연결은 앱의 조립 지점에서 맡는다. [공통 계약](../../backend/pipeline/contracts/) · [025 단계 API](../../agent-work/2611-desktop-first/progress/261125_025_agent-stage-apis.md) [CLI 왕복 수용 조건](../../agent-work/2611-desktop-first/progress/261125_022_agent-runtime-contract.md)

### 사용자 정책에 따른 실행 환경 선택

예를 들어 문서 작업에 **기기 내 처리만 허용**했다면 CLI 프로세스가 로컬에서 시작되더라도 추론 목적지가 외부인 조합은 제외한다. 적격 로컬 모델이 없으면 같은 방에서 직접 문서를 검토하거나 준비 후 재시도할 수 있다. 실행기가 스스로 권한을 넓히거나 다른 목적지로 전환할 수 없도록 pooka가 호출 전에 정책을 적용한다.

향후 조직이 허용한 원격 실행기를 검토할 때도 원본의 보관 위치, 도구를 실행할 샌드박스와 파일·네트워크 권한, 모델 추론 목적지, 공급자가 보관하는 세션 기록과 삭제 조건을 각각 확인한다. 조직 정책이 있는 배포라면 그 범위 안에서 사용자가 이번 업무에 허용한 자료와 도구만 넘긴다. 예약의 소유권과 회차 재개는 로컬 앱에 남는다. 원격 실행기의 적격성 검증과 pooka를 상시 호스팅하는 결정은 독립적이다. [제품의 배포 범위](0001-local-only-runtime.md)

## 현재 지원 경로와 장기 후보

- **현재 일반 채팅**은 사용자가 설치하고 로그인한 Claude Code·Codex로 동의한 텍스트를 전송한다. Runtime Doctor는 설치·인증·프로토콜·보호 실행 가능 여부를 점검한다. 두 CLI가 가진 도구나 공급자 세션의 모든 기능을 pooka 채팅에 노출하는 구조는 아니다. [CLI 실행](../../backend/app/services/protected_runtime/cli.py) · [Runtime Doctor](../../backend/app/services/protected_runtime/doctor.py)
- **현재 보호 문서 처리**는 발신 미리보기, 실행별 문맥 제한, 로컬 복원과 변경안 검증을 갖춘 별도 경로다. 기존 엔진 ID `managed`는 앱 관리 모델 호출이고, `claude-managed`는 격리된 로컬 Claude와 앱 관리 모델의 조합이다. Claude Managed Agents는 장기 검증 후보다. [보호 실행 사양](../specs/protected-runtime.md) · [문서 실행 코드](../../backend/app/services/protected_runtime/engines.py)
- **후속 어댑터 후보**에는 자체 경량 에이전트 루프, 승인된 사내 모델을 쓰는 에이전트, 원격 관리형 에이전트가 있다. 사내 모델 엔드포인트 연결만으로 도구와 세션을 관리하는 사내 런타임까지 지원한다고 판단할 수 없다. 어느 후보든 런타임과 모델 각각의 발신 경계를 먼저 검증한다.

관리형 실행기에서는 샌드박스 위치와 대화 기록의 보관 주체를 따로 확인해야 한다. Anthropic이 Claude Managed Agents 서비스를 운영하면 삭제 전까지 세션 기록이 남고, 고객이 샌드박스만 호스팅해도 기록은 Anthropic이 보관한다. 서비스 전체를 자체 운영하면 고객이 세션 기록을 보관하며 모델 호출에는 해당 제공자와 맺은 보관 계약이 적용된다. 이 차이를 확인할 수 있어야 로컬 문서 작업에 연결할지 판단할 수 있다. [Anthropic의 자체 운영 데이터 처리 안내](https://platform.claude.com/docs/en/managed-agents/self-hosted-data-and-access) · [API 데이터 보관 조건](https://platform.claude.com/docs/en/manage-claude/api-and-data-retention)

## 검증과 영향

첫 비교 대상은 Claude Code와 Codex의 일반 채팅이다. 동일한 가명 입력을 사용해 허용된 문맥, 결과 이벤트, 취소 뒤 남은 상태를 비교한다. 문서 검증에는 적격 실행기 또는 합성 어댑터를 사용해 같은 HWPX·Excel 자료에서 원문 근거와 수식이 보존되고, 중복 완료 이벤트에도 승인된 사본이 한 번만 반영되는지 확인한다. 실행 능력과 보호 조건이 다르면 차이도 결과에 남긴다. [공통 계약 검증 태스크](../../agent-work/2611-desktop-first/progress/261125_022_agent-runtime-contract.md)
