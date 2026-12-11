# App Router

`[locale]/` 아래의 페이지와 레이아웃이 사용자 진입점을 구성한다. `providers.tsx`는 TanStack Query, 테마, 툴팁과 토스트를 연결한다. 공용 QueryClient는 데이터 유효 기간 5분과 비활성 캐시 보관 30분을 기본값으로 쓰고, 창에 포커스가 돌아올 때는 자동 조회하지 않는다.

`(dashboard)/settings/*` 페이지는 [항목 본문](../components/settings/settings-section-body.tsx)을 그리고, 레이아웃은 [설정 보기](../components/settings/settings-view.tsx)로 대화 목록 없이 창 전체를 쓴다. 항목을 고르면 그 경로로 이동하고, Escape나 닫기는 설정 층이 기억한 설정 밖의 마지막 앱 화면(없으면 채팅)으로 이동한다. 앱 밖으로 뒤로 가지 않는다. `/settings`는 실행기 항목(`/settings/runtime`)으로 보낸다. 채팅을 유지한 채 여는 설정은 경로가 아니라 `?settings=<항목>`이다.

`api/` 아래의 Route Handler는 브라우저가 요청하는 `/api/*`를 받는다. 보호 경로는 요청 쿠키에서 세션을 확인하고 서버에서 FastAPI를 호출한다. 예를 들어 `/api/conversations`는 페이지네이션 인자를 전달하고, `/api/health`는 백엔드 상태를 반환한다. [대화 경로](api/conversations/route.ts) · [상태 경로](api/health/route.ts) · [서버 전송](../lib/server-api.ts)

대화 작업 파일의 내려받기·미리보기 경로(`api/conversations/[id]/workspace/[name]`, `…/preview`)는 `section`(`files`·`downloads`)과 하위 폴더 `dir`을 함께 전달한다. `dir`이 안전하지 않거나(제어 문자, 역슬래시, 빈·`.`·`..`·`.`으로 시작하는 구간, 절대 경로, 512자 초과) `section` 없이 오면 400으로 거절하고, 같은 이름의 최상위 파일로 대신 열지 않는다. 검사는 [`workspace-query.ts`](../lib/workspace-query.ts)에 있다.

대시보드는 [도메인 훅](../domain/dashboard/use-dashboard-data.ts)에서 상태와 대화 수를 읽어 표시한다. 요청의 언어 헤더는 [middleware.ts](../middleware.ts), 번역 로딩은 [i18n.ts](../i18n.ts), 로그인 확인은 대시보드 레이아웃의 [AuthGuard](../components/layout/auth-guard.tsx)에 있다.
