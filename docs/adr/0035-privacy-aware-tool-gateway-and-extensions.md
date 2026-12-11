# ADR 0035: 가명 경계 도구 게이트웨이, 확장(스킬·연결·플러그인), 대화 워크스페이스와 결과물

- 날짜: 2026-12-11
- 상태: 채택 · 구현 (ADR 0002, 0004, 0016, 0021, 0024, 0028, 0033, 0034 확장·개정)

## 맥락

기존 일반 채팅 실행기는 페이지 읽기 도구(`read_web_page`) 하나만 노출하거나(Claude Code·Codex·Antigravity) 텍스트 전용(API 키 실행기)이었다. 사무직 개인 사용자가 MCP·stdio·범위 같은 설정 개념 없이 동봉 스킬·도구, 외부 연결(MCP), 플러그인, 결과물(아티팩트), 대화별 워크스페이스를 POOKA의 가명처리·승인 경계 안에서 일관되게 쓸 수 있어야 한다.

## 결정

1. **공통 도구 게이트웨이(`ToolGateway`)와 권한 5단계(F0)**:
   - 모든 동봉 도구(`load_skill`, `workspace_*`, `office_files`, `kordoc_extract`, `create_artifact`, `show_ui`, `read_web_page`)와 외부 연결(MCP) 도구는 단일 `ToolGateway`를 거쳐 실행한다.
   - 권한 5단계(`1: 읽기만`, `2: 모두 묻기`, `3: 자동`(기본), `4: 신뢰한 연결 자동`, `5: 모두 자동`)로 실행기 CLI 권한 모드를 통합한다. 우회 모드(`bypassPermissions`, `danger-full-access`, `yolo` 등)는 매핑하지 않으며, 1단계는 읽기 전용 모드가 없는 CLI에서 완화하지 않고 차단한다.
   - 방 금고의 가명 토큰이 인자에 포함된 외부 연결 호출과 브라우저 `actions`는 모든 단계에서 승인 카드로 묻고, 미발급·변형 토큰과 브라우저 URL·선택자 토큰은 단계와 무관하게 즉시 거부한다. 도구 결과는 모델에 전달하기 전에 같은 방 금고와 NER(10초 상한)로 가명처리한다.
2. **4개 실행기 확장 지원 및 API 키 실행기 확장(ADR 0028 개정)**:
   - Claude Code(플랫폼 제한 해제, `--help` 점검 통과 시), Codex, Antigravity CLI(`agy acp`, 기존 `actions` 거부·상위 `.agents` 차단·165초 한도 유지), API 키 실행기(`anthropic`·`openai`·`google`, PydanticAI 다중 턴 도구 루프 및 완료 턴 합산 `api_turn_usage` 기록; `fast`·실시간 입력·보호 문서·예약 실행 제한은 유지)가 같은 도구 게이트웨이를 사용한다.
   - Archify는 모든 빌드에서 실행기 확장 목록에서 제외하고, 릴리스 빌드에서는 `설정 → 문서 도구`에서도 제외한다.
3. **방별 암호화 가명 대응표와 가명 미리보기**:
   - 일반 채팅의 가명 대응표는 기존 `file_pseudonym_vaults`(ADR 0008)와 분리된 `room_chat_pseudonym_vaults` 테이블에 별도 암호화 도메인(`pooka/chat-pseudonym-vault/v1`)으로 저장한다. 같은 대화 안에서는 멀티턴·실행기 교체에서도 동일 원문에 같은 토큰을 재사용하고, 대화 삭제 시 파기한다.
   - 화면의 복원된 실제 값에 마우스를 올리거나 초점을 주면 AI에게 보낸 가명을 보이고, `설정 → 가명처리 확인`에서 끌 수 있다.
4. **대화별 워크스페이스, 결과물(아티팩트), 확장 화면(`Settings → Extensions`)**:
   - 일반 대화는 기본 워크스페이스(`~/pooka/{대화 이름}/{context/, files/, downloads/}`)를 쓰며 작성란 칩(F11)과 `설정 → 앱 정보와 저장 공간`(F10)에서 폴더와 `files/` LRU 상한(기본 10 GB, `downloads/` 제외)을 관리한다. 대화 삭제 시 `downloads/`와 사용자 원래 폴더·파일은 보존한다.
   - 결과물(`artifacts`, `artifact_versions`)은 오른쪽 패널에서 버전 선택·비교·명시적 편집 저장(`v+1`)·`downloads/` 내보내기를 제공하며 HTML 미리보기는 네트워크 요청 0건의 오프라인 CSP 샌드박스로 렌더링한다. 2026-12-11부터 HTML·React 결과물은 스크립트를 실행하되 앱과 다른 출처에서(데스크톱 설치본은 프레임마다 별도 프로세스), 결과물 프레임 요청 0건(앱 서버·실시간 연결 포함)으로 격리해 렌더링하고, SVG는 스크립트 없는 오프라인 샌드박스로 렌더링한다(PD-58, PD-68).
   - `설정 → 확장`(`?settings=extensions`, `/settings/extensions`)에서 단일 입력칸(URL/명령/JSON/TOML/`SKILL.md`/플러그인 ZIP·폴더)으로 추가하며, 원격 연결은 HTTPS만 허용하고 로컬 명령은 추가 확정·첫 승인 전까지 기동하지 않는다. 플러그인은 스킬과 연결만 가져오고 훅과 실행 파일(`bin/`)은 제외한다. 자격 증명은 OS 키체인(Electron `safeStorage`)에만 저장한다.

## 영향

- 신규 마이그레이션: `0060_extensions_phase0`, `0061_chat_workspaces`, `0062_artifacts`, `0063_extensions_catalog`.
- 소유 사양 갱신: `docs/specs/protected-runtime.md`, `docs/specs/desktop-runtime.md`, `docs/specs/document-review.md`, `docs/specs/design-system.md`.
