# 공용 모듈

[`api-client.ts`](api-client.ts)는 브라우저의 같은 출처 `/api/*`로 JSON 요청을 보내고 `ApiError`를 제공한다. 401에서 세션 갱신을 한 번 시도하고 성공하면 원래 요청을 한 번 다시 보낸다. 여러 요청이 동시에 401을 받으면 갱신 요청을 공유한다. [`server-api.ts`](server-api.ts)는 Next.js 서버에서 FastAPI를 호출한다.

[`file-api.ts`](file-api.ts)는 첨부 파일 전송, [`cli-agui.ts`](cli-agui.ts)와 [`cli-session.ts`](cli-session.ts)는 CLI 실행 스트림과 세션 계약, [`a2ui-protocol.ts`](a2ui-protocol.ts)는 결과 카드 계약을 맡는다. [`query-keys.ts`](query-keys.ts)는 기존 TanStack Query 캐시 키를 제공한다. `workspace-*`는 화면 언어, 문구와 공용 동작을 지원한다. [`workspace-query.ts`](workspace-query.ts)는 대화 작업 파일의 `section`·`dir` 질의를 만들고 프록시에서 안전하지 않은 `dir`을 거절한다. [`backup-restore.ts`](backup-restore.ts)는 백업을 기록된 원래 위치로, 기록이 없는 예전 백업은 `files/`의 원래 이름으로 복원할 경로를 정한다. [`artifact-runtime/`](artifact-runtime/)는 HTML·React 결과물이 도는 문서를 만든다: 문서 맨 앞의 CSP, 응답 확인·오류 신호, React 결과물은 앱 쪽 Sucrase 변환과 허용 모듈 검사, Tailwind CSS 미리 생성, `public/artifact-runtime/`의 내장 런타임(`scripts/build-artifact-runtime.mjs`가 `dev`·`build` 전에 만듦).

기존 기능의 개별 API 함수 중 일부가 여기에 있다. 신규 또는 이전하는 개별 엔드포인트 함수의 위치는 [API 레이어](../api/README.md)다.

[`settings-sections.ts`](settings-sections.ts)는 설정 항목 ID, 순서, 각 `/settings/*` 경로와 `?settings=` 매개변수 이름을 정한다. [`workbench-routes.ts`](workbench-routes.ts)는 `/api/workbench/*`가 FastAPI로 넘길 수 있는 메서드와 경로의 허용 목록이다.

웹 검색 카드와 출처 목록은 공용 `displayHostname`으로 URL의 호스트명을 표시한다. 앞의 `www.`는 생략하고 URL을 읽을 수 없으면 받은 문자열을 표시한다. [공용 URL 함수](utils.ts)
