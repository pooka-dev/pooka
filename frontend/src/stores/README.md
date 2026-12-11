# 클라이언트 스토어

Zustand가 여러 컴포넌트에서 공유하는 화면 상태를 보관한다. 채팅과 대화 스토어는 선택한 대화, 표시 메시지와 스트리밍 상태를 관리한다. 사이드바·파일 미리보기·출처·시작 가이드 스토어는 열린 패널 상태를 보관한다. 시작 가이드 스토어는 마치지 않고 닫은 사용자 ID만 `localStorage`에 남겨 다음 실행에서 자동으로 다시 열지 않는다. [시작 가이드](setup-guide-store.ts)

화면 설정 스토어는 JSON의 기본값과 범위를 읽는다. 데스크톱에서는 앱 브리지로 읽고 쓰며, 웹에서는 같은 출처 `localStorage`의 `pooka.workspace-view.v3`를 사용하고, 없으면 v2 값을 읽어 옮긴다. 작업 그리드 패널의 순서(`paneOrder`)와 종류별 폭(`paneWidths`)도 여기에 저장하며, 데스크톱 저장 검사(`desktop/workspace-view-values.cjs`)와 같은 범위를 쓴다. 인증 스토어는 사용자와 로그인 상태를 저장한다. WebSocket에서 참조하는 `AuthState.accessToken` 필드는 저장 대상에서 제외한다. [화면 설정](workspace-view-store.ts) · [인증](auth-store.ts)

[설정 화면 스토어](settings-view-store.ts)는 창 전체를 덮는 설정의 열린 항목과 연 조작을 보관한다. 닫으면 연 조작을 돌려주어 포커스를 되돌린다. 주소의 `?settings=<항목>`과 동기화는 [설정 층](../components/settings/settings-overlay.tsx)이 맡고, 항목 목록과 경로는 [설정 항목](../lib/settings-sections.ts)에 있다. `open(항목, 연 조작, focusTarget)`의 `focusTarget`(예: `discovered`)은 그 항목이 그려진 뒤 보여 줄 부분이다. 항목이 `takeFocusTarget()`으로 꺼내 그 부분에 포커스를 두고, 설정 층은 대기 중인 대상이 있으면 제목 포커스를 건너뛴다(1.5초 안에 아무도 꺼내지 않으면 제목으로 간다).

새 HTTP 기능의 서버 캐시는 [도메인 훅](../domain/README.md)이 관리한다. 기존 로그인 확인처럼 스토어에 있는 요청은 해당 구현에서 확인할 수 있다.
