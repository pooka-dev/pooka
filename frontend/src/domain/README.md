# 도메인 훅

브라우저 화면에 필요한 서버 상태를 기능별 훅으로 제공한다. 조회는 `useQuery`, 변경은 `useMutation`을 사용한다. 훅이 [API 함수](../api/README.md)를 호출하고 쿼리 키, 캐시·무효화, 응답에서 필요한 값의 계산을 맡는다. 기존 키는 [query-keys.ts](../lib/query-keys.ts)를 재사용한다.

현재 [대시보드의 `useDashboardData`](dashboard/use-dashboard-data.ts)는 상태와 대화 수를 독립적으로 조회한다. 상태 조회의 유효 기간은 60초다. 대화 수는 `limit=1` 응답의 `total`을 쓰고, 집계 값이 없는 응답은 `items` 길이 또는 0으로 표시한다. 캐시 키는 `['health']`와 `['conversations', 'count']`다.

[실행 환경 점검 훅](runtime/use-runtime-doctor.ts)은 `['workbench', 사용자 ID, 'runtime/doctor']`를 5분 동안 새 값으로 보고, 앱이 실행되는 동안 1시간까지 메모리에 둔다. 점검은 요청마다 모든 CLI를 실행하므로 방을 다시 열거나 창으로 돌아와도 바로 다시 점검하지 않는다. 계정·키·기본 모델·ego lite 설치가 바뀌면 무효화로 즉시 다시 읽는다. 다시 읽는 동안에는 이전 결과를 그대로 보이고, 결과가 없을 때만 `runtimeDoctorChecking`이 점검 중으로 본다. 이전 결과가 있으면 다시 읽기 실패(`runtimeDoctorError`)로 작성란을 막지 않는다. 설치 안내와 실행 환경 설정은 `fresh`로 열 때마다 다시 점검한다(앱 밖 설치·로그아웃 확인용). 실행기 확인이 전송을 거절하면(503) 채팅이 바로 다시 점검한다. 로그인 사용자가 바뀌거나 로그아웃하면 쿼리 캐시 전체를 비운다. 결과는 디스크에 저장하지 않는다(계정 이메일이 들어 있다).

[CLI 계정 훅](runtime/use-cli-account.ts)은 실행기별 로그인 상태를 `['cli-account', 사용자 ID, 실행기]`로 조회하고 대기 중에는 1.5초마다 다시 읽는다. 대기에서 연결로 바뀌거나 연결을 해제하면 실행 환경 점검(`['workbench', 사용자 ID, 'runtime/doctor']`)을 무효화한다.

[기본 모델 훅](runtime/use-default-model.ts)은 채팅 실행기의 기본 모델을 저장하고 실행 환경 점검을 무효화한다. 점검 결과의 `model`이 저장한 모델을, `saved_model`이 사용자의 선택을 알려 준다.

[토큰 사용량 훅](runtime/use-token-usage.ts)은 API 키 실행기의 토큰 합계를 `['token-usage', 사용자 ID, 방 ID 또는 'all']`로 조회한다(30초 동안 새 값으로 본다). 채팅이 사용량과 함께 저장된 응답을 받으면 `['token-usage', 사용자 ID]` 아래의 모든 합계를 무효화한다.

[문서 도구 훅](runtime/use-document-tools.ts)은 `['document-tools', 사용자 ID]`로 30초 동안 결과를 재사용하고 **다시 점검**에서 다시 읽는다. [가명처리 확인 훅](runtime/use-masking-preview.ts)은 변경으로 보내고 `gcTime: 0`이라 입력한 예시를 캐시에 남기지 않는다. [기본 브라우저 훅](desktop/use-monitor-browser.ts)은 저장한 사용자로 인증 스토어를 바꾸고, [Chrome 프로필 훅](runtime/use-chrome-profile.ts)은 Chrome 업무 프로필 창을 연다.

[사용 통계 훅](analytics/use-analytics.ts)은 이 설치의 동의 상태를 `['analytics', 사용자 ID]`로 조회한다. 동의했을 때만 화면 경로가 바뀔 때마다 한 번 보내며, 백엔드가 알려진 경로 템플릿만 남긴다. `scopeNotice`는 늘어난 항목 알림을 본 것으로 기록한다([알림](../components/settings/usage-scope-notice.tsx)).

[장부 훅](documents/editor.ts)은 방·장부별 그리드와 초안을 조회하고, 편집 화면을 닫으면 원문 조회 캐시를 회수한다. 쓰기는 현재 버전과 편집 리비전을 함께 보낸다.

기존 채팅·인증·공유와 일부 작업 공간의 네트워크 훅은 [훅 레이어](../hooks/README.md)와 해당 컴포넌트에 있다. 새 호출과 이전하는 호출에 이 레이어의 경계를 적용한다.
