# 컴포넌트

채팅의 입력과 응답은 `chat/`, 문서 검토·실행·예약 조작은 `workbench/`, 예약 시간표는 `schedule/`에 있다. `a2ui/`는 구조화된 결과 카드를 렌더링한다. `ui/`와 `theme/`에는 화면 간 공용 부품과 테마 적용이 있다. [프런트엔드 가이드](../../README.md) · [데스크톱 화면 사양](../../../docs/specs/desktop-runtime.md)

첫 데스크톱 채팅과 실행 환경 설정은 [시작 가이드](workbench/desktop-setup-guide.tsx)를 공유한다. 가이드에서 설치·인증 상태를 다시 조회하며 완료 시각은 로컬 사용자 프로필에 저장한다. Claude Code·Codex·Antigravity CLI의 계정 연결은 [연결 컴포넌트](workbench/cli-connect.tsx) 하나를 시작 가이드, 설정의 실행 환경, 채팅의 실행기 안내와 모델 팝오버에서 함께 쓴다. Antigravity CLI는 연결 전에 [로그인 방식](workbench/antigravity-login-method.tsx)을 고르고, 로그인 중에는 코드 입력란을 펼쳐 둔다. 연결 해제는 설정에서만 보이며 [확인 대화상자](ui/confirm-dialog.tsx)를 거친다. 삭제·실행 중단·미저장 편집 버리기 같은 확인도 같은 대화상자를 쓴다.

`layout/dashboard-frame.tsx`는 채팅과 관리 화면의 탐색을 고른다. 채팅 폭에 따른 목록·작업줄·읽기 폭은 `chat/conversation-layout.module.css`의 컨테이너를 쓴다. 목록과 명령 팔레트에서 같은 방 선택 훅을 사용한다. 예약은 왼쪽 탐색에서 가운데 화면에 열고 채팅 컴포넌트를 유지한다. 오른쪽 파일 패널은 대화에서 선택한 첨부와 에이전트 문서를 읽고 지원 형식의 사본을 편집한다.

`chat/use-chat-history.ts`는 채팅과 예약 사이의 뒤로 가기 기록을 현재 창의 채팅 화면에 둔다. 방을 이동할 때는 `useConversations`의 이동 버전을 읽고, 실제로 이전 화면이 표시되면 기록을 한 단계 되돌린다. 방 열기 요청이 일시적으로 실패하거나 사용자가 이동을 취소하면 기록을 유지한다. 삭제 등으로 방이 없다는 응답을 받으면 해당 방을 기록에서 지운다.

`workbench/cli-message-queue.ts`는 CLI 대기 입력을 현재 작업공간의 방별 메모리에 둔다. `cli-queue-panel.tsx`는 작성란 위에서 대기 목록과 개별 전송을 보여준다. 새 턴과 현재 실행으로 보내는 입력은 각각 기존 CLI 발신 경로를 쓴다. [일반 채팅 사양](../../../docs/specs/protected-runtime.md#채팅방의-실행기)

화면은 이벤트, 표시 문구, 로딩·실패 상태를 사용자에게 보여준다. 신규 또는 이전한 HTTP 기능은 [도메인 훅](../domain/README.md)의 데이터를 쓴다. 현재 작업 공간과 관리자 화면 일부의 직접 호출은 각 기존 구현에 있다. 파일이나 스트림의 계약은 [공용 모듈](../lib/README.md)에 있다.

채팅의 기본 도구 카드는 인자 객체와 JSON 문자열을 들여써서 표시하고, 일반 문자열은 그대로 보여 준다. 원시 보기에는 인자가 없는 경우의 안내와 원본 출력이 표시된다. 기본 보기에서는 출력이 객체나 배열이면 들여쓰고 나머지는 텍스트로 보여 준다. [기본 도구 카드](chat/tool-results/generic.tsx)
