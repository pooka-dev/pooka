# 화면 경로와 진입 조건

**배포 앱의 시작 화면은 `/chat`이다.** Electron은 기기 세션을 준비한 뒤 이 경로를 연다. 웹 홈은 pooka 제품을 소개한다. 웹 소스에 있는 가입, 요금, 팀 온보딩과 관리자 화면은 템플릿에서 이어졌다. 아래 주소는 주소창에 보이는 경로다. Next.js가 내부에서 기본 언어 `en`을 붙이며, `/en/…`을 직접 열면 짧은 주소로 돌려보낸다. 로컬 빌드에서 `/en/dashboard`는 307로 `/dashboard`를 가리켰다. **배치 제안** 열은 [Zero UI](../zero-ui/README.md)의 채팅·예약 두 화면 시안에서 그 경로를 둘 위치다. ‘기본 동선 밖’은 상시 메뉴에 두지 않는다는 뜻이며, 템플릿 화면과 데모는 [유지한다](../../docs/adr/0007-keep-template-surfaces.md). [Electron 진입점](../../desktop/main.cjs) · [주소 규칙](../../frontend/next.config.ts) · [제품 목표](../../docs/product-plan.md#제품-목표)

## 데스크톱 작업과 목업

| 경로 | 사용자가 보는 것과 하는 일 | 상태를 판별하는 방법 | 배치 제안 |
|---|---|---|---|
| `/chat`, `/chat?id=…` | 대화방을 선택하거나 새 대화를 열고, 입력창과 방 작업에서 문서·웹·실행기를 다룬다. 기존 대화 주소로 다시 들어오면 목록과 메시지를 읽는다. | 기기 세션 또는 웹 로그인이 필요하다. 아직 대화가 없는 첫 화면과 방이 선택된 뒤의 상태가 다르다. [채팅 페이지](../../frontend/src/app/%5Blocale%5D/%28dashboard%29/chat/page.tsx) · [방 작업](../../frontend/src/components/workbench/room-workbench.tsx) | **채팅.** 빈 방에서는 요청 입력, 기존 방에서는 최근 메시지와 처리할 선택을 보여준다. 방 식별자가 있는 주소는 그 방으로 연다. |
| `/prototype` | 한국어 예시 채팅방에서 출처, 셀 변경안, 승인, 예약 패널을 조작한다. 좁은 창에서는 방 목록과 예약을 별도 패널로 연다. | 인증 없이 여는 독립 목업이다. 초기 방과 채팅은 예시 데이터이며 승인·일정 편집은 컴포넌트 메모리에 남는다. 새로 고치면 초기 상태가 돌아온다. [목업 컨테이너](../../frontend/src/components/prototype/prototype-workspace.tsx) · [표시 데이터](../../frontend/src/components/prototype/prototype-data.ts) | **설계·개발 전용.** 과거 목업은 비교 자료로 둔다. 시안의 확정·실행을 실제 기기 데이터와 분리한다. |

## 로그인 전후와 첫 사용

| 경로 | 진입 조건과 화면 역할 | 배치 제안 |
|---|---|---|
| `/` | 비로그인 상태에서 제품 소개와 업무 사례를 읽고 미리보기나 설치 안내를 연다. 상단 메뉴에서 한국어와 영어를 전환한다. 기존에 촬영한 [템플릿 홈](screenshots/web-home.png)은 개편 전 화면이다. [현재 랜딩](../../frontend/src/app/%5Blocale%5D/page.tsx) · [서비스 사례 편집](../landing/README.md) | **기본 동선 밖.** 데스크톱 첫 화면에서 제외한다. 설치본은 기기 세션을 준비하고 채팅을 연다. |
| `/pricing` | 웹 주소로 직접 연다. 월·연 주기를 바꿀 수 있고 청구 API에 활성 요금이 없으면 예시 카드가 표시된다. [요금](../../frontend/src/app/%5Blocale%5D/pricing/page.tsx) | **기본 동선 밖.** 데스크톱 첫 화면에서 제외한다. |
| `/login`, `/register` | 이메일·비밀번호로 로그인하거나 계정을 만든다. 가입 성공 → 로그인, 로그인 성공 → 일반 사용자는 채팅, 관리자는 대시보드로 이동한다. 소셜 로그인 버튼은 빌드에 지정된 공급자만 표시한다. [로그인](../../frontend/src/components/auth/login-form.tsx) · [가입](../../frontend/src/components/auth/register-form.tsx) · [역할별 이동](../../frontend/src/hooks/use-auth.ts) | **인증 전용.** 이메일 계정 흐름을 업무 메뉴와 분리한다. 직접 접근에는 기존 인증 규칙을 적용하고 비밀번호는 전용 입력에서만 받는다. |
| `/forgot-password`, `/reset-password` | 이메일 입력 후 재설정 안내를 받는다. 재설정 주소에 토큰이 없으면 만료·누락 안내에서 다시 요청하거나 로그인할 수 있다. 실제 메일 전달과 토큰 사용은 별도의 메일 환경이 필요한 검증 대상이다. [요청 폼](../../frontend/src/components/auth/forgot-password-form.tsx) · [재설정 페이지](../../frontend/src/app/%5Blocale%5D/%28auth%29/reset-password/page.tsx) | **인증 전용.** 업무 메뉴와 분리하고 비밀번호는 전용 입력에서만 받는다. |
| `/magic-link-sent`, `/auth/magic-link`, `/auth/callback` | 순서대로 메일 확인 안내, 매직 링크 토큰 확인, OAuth 결과 수신 화면이다. 링크 발급 상태와 콜백 입력에 따라 성공·실패·로그인 복귀로 갈린다. [메일 안내](../../frontend/src/app/%5Blocale%5D/%28auth%29/magic-link-sent/page.tsx) · [토큰 확인](../../frontend/src/app/%5Blocale%5D/auth/magic-link/page.tsx) · [콜백](../../frontend/src/app/%5Blocale%5D/auth/callback/page.tsx) | **인증 전용.** 필요한 시점에만 연다. 성공하면 허용된 진입점으로 복귀하고, 누락·만료 시 다시 로그인할 수 있다. |
| `/onboarding`, `/onboarding/[step]` | 단계 화면에 로그인이 필요하다. 기본 주소는 브라우저에 저장된 마지막 단계나 `welcome`으로 이동한다. 순서는 `welcome → agent → data → team → done`이다. 완료에서 첫 채팅이나 대시보드로 갈 수 있다. 대시보드의 미완료 배너에서도 진입한다. 등록되지 않은 단계 `/onboarding/unknown`은 404를 반환했다. [단계와 저장 위치](../../frontend/src/components/onboarding/onboarding-state.ts) · [단계 라우트](../../frontend/src/app/%5Blocale%5D/onboarding/%5Bstep%5D/page.tsx) · [배너](../../frontend/src/components/dashboard/onboarding-banner.tsx) | **채팅 → 첫 선택.** 설치본에 필요한 실행기·자료 준비만 첫 작업에서 묻는다. 팀 초대·프레임워크 선택은 기본 동선 밖이다. 준비를 건너뛰고 로컬 작업을 시작할 수 있다. |

온보딩의 `agent`는 PydanticAI·LangGraph·DeepAgents 선택을 브라우저에 저장한다. 실제 채팅에서 선택하는 Claude Code·Codex 실행기와 독립적이다. `data`의 파일 추가·Drive 연결과 `team`의 초대는 화면 안내까지 진행되며 여기서 업로드·동기화·이메일 발송을 수행하지 않는다. [프레임워크 선택](../../frontend/src/components/onboarding/step-agent.tsx) · [자료 선택](../../frontend/src/components/onboarding/step-data.tsx) · [팀 초대](../../frontend/src/components/onboarding/step-team.tsx)

## 대시보드와 설정

공통 레이아웃은 세션을 확인하는 동안 로딩 상태를 표시하고 실패하면 `/login`으로 보낸다. 탐색 메뉴에 대시보드·채팅·프로필이 있고, 작은 창에서는 하단 탐색도 제공한다. [인증 가드](../../frontend/src/components/layout/auth-guard.tsx) · [탐색 메뉴](../../frontend/src/components/layout/sidebar.tsx) · [하단 탭](../../frontend/src/components/layout/mobile-tab-bar.tsx)

| 경로 | 사용자가 확인하거나 바꾸는 대상 | 배치 제안 |
|---|---|---|
| `/dashboard` | 새 채팅, 대화 수, 서비스 상태, 최근 활동과 바로가기를 한곳에서 본다. 관리자는 추가 관리 링크를 본다. [대시보드](../../frontend/src/app/%5Blocale%5D/%28dashboard%29/dashboard/page.tsx) | **채팅·예약.** 최근 업무는 방 선택에서, 예정된 일은 예약 목록에서 찾는다. 활동·사용량 통계는 기본 동선 밖이다. 채팅으로 돌아올 때 마지막 작업을 유지한다. |
| `/profile`, `/settings`, `/settings/profile` | 처음 두 주소는 프로필 설정으로 이동한다. 사진·이름·이메일과 활성 세션 영역이 있다. 세션 조회 성공 여부에 따라 세션 영역 표시가 달라진다. [프로필](../../frontend/src/app/%5Blocale%5D/%28dashboard%29/settings/profile/page.tsx) | **요청 시 계정 보조 화면.** 웹 프로필과 설치본 기기 프로필의 범위를 구분한다. |
| `/settings/account` | 비밀번호 변경, 전체 기기 로그아웃, 계정 삭제를 제시한다. 각 동작은 API 결과에 따라 완료나 오류를 알린다. 이 조사에서는 계정 변경·삭제를 실행하지 않았다. [계정 설정](../../frontend/src/app/%5Blocale%5D/%28dashboard%29/settings/account/page.tsx) | **요청 시 계정 보조 화면.** 비밀번호 변경·세션 해제·계정 삭제는 본인 확인과 대상 확인을 거친다. |
| `/settings/appearance`, `/settings/notifications` | 테마는 밝게·어둡게·시스템을 제공한다. 알림 채널 선택은 브라우저의 localStorage에 저장하므로 이메일 전달 또는 예약 실행 상태와 독립적이다. [테마](../../frontend/src/app/%5Blocale%5D/%28dashboard%29/settings/appearance/page.tsx) · [알림](../../frontend/src/app/%5Blocale%5D/%28dashboard%29/settings/notifications/page.tsx) | **요청 시 환경 선택.** 테마는 기기 환경, 알림은 전달 방식 설정으로 연다. 알림을 꺼도 예약의 켜짐 여부는 예약 목록에 따로 표시한다. |
| `/settings/slash-commands` | 기본 명령을 끄거나 사용자 단축 프롬프트를 등록한다. 현재 설치본의 채팅은 assistant-ui 입력창을 쓰며 이 목록을 불러오지 않는다. 명령 팔레트는 템플릿의 기존 채팅 입력기에만 연결되어 있다. [설정 편집기](../../frontend/src/components/settings/slash-commands-manager.tsx) · [현재 채팅 진입점](../../frontend/src/components/chat/chat-container.tsx) · [CLI 입력창](../../frontend/src/components/workbench/cli-thread.tsx) · [기존 입력기](../../frontend/src/components/chat/chat-input.tsx) | **기본 동선 밖.** 설치본 채팅 입력과 연결될 때까지 자연어 예약·명령의 진입점으로 안내하지 않는다. |

## 관리·공유·개발 화면

관리 메뉴 노출 조건은 `role === "admin"`이다. 관리 레이아웃은 로그인 가드를 상속하고 각 관리 API가 역할을 확인한다. 임시 SQLite와 합성 계정으로 `GET /api/admin/users`와 `GET /api/admin/stats`를 확인했다. 두 API 모두 비로그인은 401, 일반 계정은 403, 관리자 계정은 200을 반환했다. 일반 사용자가 직접 URL을 입력할 때 관리 레이아웃의 표시와 데이터 열람 권한을 구분해야 한다. 시스템 탭이 읽는 기본 `/api/health`는 비로그인 상태에서도 200이었다. [관리 탭](../../frontend/src/app/%5Blocale%5D/%28dashboard%29/admin/layout.tsx) · [권한 판정](../../frontend/src/lib/admin-auth.ts) · [역할 검사](../../frontend/src/lib/utils.ts)

| 경로 | 화면 역할과 확인 조건 | 배치 제안 |
|---|---|---|
| `/admin`, `/admin/users` | 개요는 사용자·대화 집계 및 최근 활동, 사용자 목록은 검색·정렬·페이지 이동과 계정별 관리 행동을 제공한다. 개요에 노출되는 Stripe events 바로가기에는 대응하는 페이지 파일이 없다. 주소 `/admin/stripe-events`는 로컬 빌드에서도 404였다. [개요](../../frontend/src/app/%5Blocale%5D/%28dashboard%29/admin/page.tsx) · [사용자 목록](../../frontend/src/app/%5Blocale%5D/%28dashboard%29/admin/users/page.tsx) | **권한이 있는 관리자의 보조 화면.** 일반 방의 채팅이나 선택에서 관리 도구를 제안하지 않는다. 직접 접근과 데이터 요청에서 역할 검사를 유지한다. |
| `/admin/conversations`, `/admin/ratings`, `/admin/system` | 대화는 사용자·상태로 찾고 데모 노출을 전환한다. 평점은 기간별 요약과 내보내기, 시스템은 상태와 새로고침을 제공한다. 운영 화면의 통계는 현재 열린 로컬 DB와 서비스에 의존한다. [대화](../../frontend/src/app/%5Blocale%5D/%28dashboard%29/admin/conversations/page.tsx) · [평점](../../frontend/src/app/%5Blocale%5D/%28dashboard%29/admin/ratings/page.tsx) · [시스템](../../frontend/src/app/%5Blocale%5D/%28dashboard%29/admin/system/page.tsx) | **권한이 있는 관리자의 보조 화면.** 위와 같다. |
| `/demo`, `/demo/[id]` | 공개 데모 갤러리에서 선택한 대화를 재생하거나 목록으로 돌아간다. 관리자 소유의 예시 대화 한 건을 데모로 지정했을 때 상세 페이지가 200을 반환하고 제목이 렌더링됐다. 목록이 비었거나 데이터가 없을 때의 안내도 있다. [갤러리](../../frontend/src/app/%5Blocale%5D/demo/page.tsx) · [상세](../../frontend/src/app/%5Blocale%5D/demo/%5Bid%5D/page.tsx) | **기본 동선 밖.** 명시적으로 연 시연 흐름에 둔다. 합성 결과에서 실제 방을 수정하거나 예약을 만들지 않는다. |
| `/shared/[token]` | 데스크톱의 같은 루프백 서비스 안에서 링크가 가리키는 대화를 읽는 페이지다. **현재 유효한 합성 링크도 ‘Share link not found’로 표시됐다.** 조회 서비스가 `{conversation, share}`를 반환하고 FastAPI 라우트는 평평한 대화 객체를 요구해 응답 검증이 500으로 끝났다. 화면은 상류 오류와 만료를 같은 안내로 표시했다. [공유 페이지](../../frontend/src/app/%5Blocale%5D/shared/%5Btoken%5D/page.tsx) · [응답 선언](../../backend/app/api/routes/v1/conversations.py) · [공유 조회](../../backend/app/services/conversation_share.py) | **읽기 전용 보조 화면.** 링크가 가리키는 결과만 보여주고 기기 밖에서의 접근 가능 여부를 안내한다. |
| `/dev/components` | 디자인 토큰, 공용 컨트롤과 채팅·외부 전송·문서 검토·예약을 조작하는 개발 전용 갤러리다. 합성 자료로 실행하며 로그인 없이 열 수 있다. 프로덕션 응답은 404다. [개발 갤러리](../../frontend/src/app/dev/components/page.tsx) | **설계·개발 전용.** 개발용 구성요소 모음은 비교 자료로 둔다. |

목록 기준은 `frontend/src/app/**/page.tsx` 30개다. 같은 페이지로 이동하는 주소와 동적 파라미터의 여러 상태는 같은 행에 모았다. 로컬 API 응답을 별도로 기재한 곳을 제외한 각 행은 해당 라우트와 컴포넌트의 코드에서 읽은 동작이다. 브라우저에서 촬영한 각 단계와 실제 표시 문구는 [웹 화면 갤러리](./gallery.html#web)에서, 전체 흐름과 촬영 조건은 [현재 화면 기획서](./README.md)에서 확인할 수 있다.
