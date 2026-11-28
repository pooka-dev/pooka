# 공용 타입

여러 레이어에서 쓰는 TypeScript 계약이 있다. [`api.ts`](api.ts)는 상태 및 공용 응답 형식, [`conversation.ts`](conversation.ts)는 대화·메시지·목록·공유 데이터, [`chat.ts`](chat.ts)는 클라이언트 채팅 메시지와 도구 상태, [`auth.ts`](auth.ts)는 사용자와 인증 데이터를 정의한다.

HTTP 응답 타입은 필드명, `null`, 선택 필드와 목록 구조를 API와 맞춘다. 화면 전용 형태와 변환은 해당 도메인 또는 컴포넌트에 둔다. 타입을 바꿀 때는 [API 함수](../api/README.md)와 [도메인 훅](../domain/README.md)이 읽는 필드를 함께 확인한다.
