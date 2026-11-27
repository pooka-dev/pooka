---
id: "261126_012_native-cli-round-trip"
date: "2026-11-26"
task: "native-cli-round-trip"
status: pending
owner: "사용자"
related-code:
  - backend/app/services/protected_runtime/cli.py
  - backend/app/services/protected_runtime/session_view.py
  - backend/app/api/routes/v1/runtime.py
links:
  - 261125_022_agent-runtime-contract
  - 261126_010_cli-session-view
---

# 로그인한 Claude Code·Codex 실제 왕복 기록 (NAT-01·NAT-06)

## 왜 사람이 해야 하나

두 CLI의 실제 계정으로 합성 질문을 보낸다. 사용자 구독 계정으로 외부에 발신하므로 사용자가 확인하고 실행해야 한다. 합성 실행 파일로는 실제 CLI 버전의 신호 형식과 프로세스 정리를 증명할 수 없다. [TDD 케이스 NAT-01·NAT-06](../2611-desktop-first/agent-pipeline-tdd.md#cli와-추론-실환경-케이스) · [022 런타임 계약](../2611-desktop-first/progress/261125_022_agent-runtime-contract.md) · [세션 보기](../2611-desktop-first/done/261126_010_cli-session-view.md)

## 절차

1. 지원 버전의 Claude Code와 Codex에 각각 로그인한다. 클라이언트 버전, 플랫폼, 사용한 모델을 적는다.
2. 임시 `SQLITE_DB_PATH`로 앱을 실행하고 새 방을 만든다.
3. **NAT-01.** 각 CLI에 개인정보가 없는 합성 질문을 한 번 보낸다. 세션 보기를 열고 닫고 다시 연다. 시작 확인·텍스트·정상 완료·저장 후 재조회가 성립하는지, 같은 실행만 보이는지, 추가 CLI 프로세스가 0개인지, 발신·저장 횟수가 각각 1인지 기록한다.
4. **NAT-06.** 각 CLI에 합성 질문을 보내고 완료 신호가 오기 전에 중지한다. 로컬 프로세스 종료 확인, `done`과 완료 턴 0건을 기록한다. 취소가 성공 신호와 경쟁했으면 그 사실을 적고 이 사례에서 제외한다.
5. 결과를 022의 검증 기록에 옮긴다.

## 완료 조건

- [ ] 두 CLI 각각 NAT-01의 실행·발신·저장 횟수와 세션 보기 출력 격리를 기록했다.
- [ ] 두 CLI 각각 NAT-06의 완료 전 중지 결과를 기록했다.
- [ ] 클라이언트 버전, 플랫폼, 계정 확인 범위를 기록했다.

<!-- 시크릿은 키 이름과 저장 위치만 기록한다. -->
