# 확장 기능 화면 문구 표 (한국어·영어) — Claude 안

> 작성: Claude (claude-opus-5-5), 2026-12-11. [화면·흐름 사양](done/261211_P01_extensions-ui.md)과 [목업](mockups/extensions-ui.html)의 사용자에게 보이는 문구를 영어로 미리 옮겼다. 키는 제안이며 구현 때 `frontend/messages/{ko,en}.json` 구조에 맞춘다. `{count}`, `{name}` 같은 자리 표시는 ICU 형식이다.
>
> 2026-12-11 원어민 관점 검토를 반영했다. 근거는 맨 아래 [원어민 검토](#원어민-검토)에 있다.

## 용어

| 한국어 | English | 메모 |
| --- | --- | --- |
| 확장 | Extensions | 설정 항목 이름 (PD-17) |
| 스킬 | Skill | |
| 연결 | Connector | MCP 서버. 사용자 화면에는 "MCP"를 쓰지 않는다 |
| 플러그인 | Plugin | |
| 연동 / 연동됨 / 연동 해제 | Enable / Enabled / Disabled | PD-17, PD-25. 원격 연결의 로그인 상태만 Connected |
| 결과물 | Artifact | |
| 권한 | Permissions (칩) · Permission level (설정) | 영어권 제품이 모두 "permission mode"라고 부른다. 한국어도 "권한"으로 맞춤(2026-12-11 사용자) |
| 가명 / 가명처리 | Pseudonym / Pseudonymized | 기존 "가명처리 확인" 설정과 같은 말 |
| 실제 값 | Original value | "real value"는 영어에서 뜻이 흐리다 |
| 실행기 | Runner | 기존 설정 항목과 같음 |
| 워크스페이스 / 기본 워크스페이스 | Workspace / Default workspace | |
| AI가 만든 화면 | Built by the assistant | 기존 A2UI 라벨(`a2ui-surfaces.tsx:145`) 재사용 |

## 권한 (F0, M13)

| 키 | 한국어 | English |
| --- | --- | --- |
| reviewLevel.chip | 권한 | Permissions |
| reviewLevel.menuTitle | 권한 · 이 대화 | Permissions · this chat |
| reviewLevel.default | 기본 | Default |
| reviewLevel.l1.name | 읽기만 | Read only |
| reviewLevel.l1.desc | 읽기만 합니다. 파일을 만들거나 외부로 보내지 않습니다 | Reads only. Doesn't create files or send anything out. |
| reviewLevel.l2.name | 모두 묻기 | Always ask |
| reviewLevel.l2.desc | 로컬 도구도 매번 묻습니다 | Asks before every tool, including local ones. |
| reviewLevel.l3.name | 자동 | Auto |
| reviewLevel.l3.desc | 로컬 도구는 자동, 외부 연결은 매번 묻습니다 | Local tools run automatically. Connectors ask every time. |
| reviewLevel.l4.name | 신뢰한 연결 자동 | Auto for trusted connectors |
| reviewLevel.l4.desc | 신뢰로 표시한 연결은 묻지 않습니다 (가명 그대로 보냄) | Trusted connectors run without asking, using pseudonyms. |
| reviewLevel.l5.name | 모두 자동 | Auto for all |
| reviewLevel.l5.desc | 모든 연결을 묻지 않습니다 (가명 그대로 보냄) | All connectors run without asking, using pseudonyms. |
| reviewLevel.invariant | 실제 값을 되돌려 보내는 호출은 어느 수준에서도 묻습니다 | Calls that send original values always ask, at every level. |
| reviewLevel.fallback | 이 실행기에서는 {level}단계로 동작 | Runs as level {level} with this runner |
| reviewLevel.confirmAll.title | 모두 자동으로 바꿀까요? | Switch to Auto for all? |
| reviewLevel.confirmAll.body | 모든 연결이 묻지 않고 호출합니다. 가명은 그대로 보내고, 실제 값을 보내는 호출은 계속 묻습니다. | Every connector will run without asking, using pseudonyms. Calls with original values will still ask. |
| reviewLevel.confirmAll.confirm | 모두 자동 | Switch |
| common.cancel | 취소 | Cancel |

## 도구 활동과 가명 미리보기 (F1, M1)

| 키 | 한국어 | English |
| --- | --- | --- |
| activity.summary | 도구 {count}개 사용 | Used {count, plural, one {# tool} other {# tools}} |
| activity.expand / collapse | 펼치기 / 접기 | Show / Hide |
| activity.skillRead | 스킬 읽음: {name} | Read skill: {name} |
| activity.attachmentRead | 첨부 읽음: {name} | Read attachment: {name} |
| activity.documentCreated | 문서 만듦: {name} → 결과물 v{version} | Created {name} → artifact v{version} |
| activity.documentUpdated | 문서 수정함: {name} → v{version} | Updated {name} → v{version} |
| activity.fileReplaced | {name} 교체함 · 원본 보관 | Replaced {name} · original backed up |
| activity.pseudonymized | 가명처리됨 | Pseudonymized |
| pseudonymHover.tooltip | AI에게는 {token}로 보냈습니다 | Sent to the AI as {token} |
| settings.pseudonym.preview.title | 가명 미리보기 | Pseudonym preview |
| settings.pseudonym.preview.desc | 실제 값에 마우스를 올리면 AI에게 보낸 가명을 보입니다 | Hover over an original value to see the pseudonym the AI received. |

## 결과물 (F2, M1·M2·M12)

| 키 | 한국어 | English |
| --- | --- | --- |
| artifact.cardLabel | 결과물 | Artifact |
| artifact.updated | 방금 갱신 | Updated just now |
| artifact.panelOpen / panelCollapse | 패널 열기 / 패널 접기 | Show panel / Hide panel |
| artifact.compare | 비교 | Compare |
| artifact.compareEnd | 비교 끝내기 | Exit comparison |
| artifact.export | 내보내기 | Export |
| artifact.exportAs | {format}으로 내보내기 | Export as {format} |
| artifact.saveEdit | 편집 완료 / 저장 | Save edits |
| artifact.originUserEdit | 사용자 편집 | Edited by you |
| artifact.restoreBackup | 원본으로 복원 | Restore original |
| artifact.restoreConfirmTitle | 현재 {name}을 이 백업으로 바꿀까요? | Replace {name} with this backup? |
| artifact.restoreConfirmBody | 지금 파일은 새 백업 사본으로 남기고 선택한 백업 내용으로 복원합니다. | The current file will be backed up before restoring this version. |
| artifact.versionMenu | 버전 | Versions |
| artifact.revertRequest | v{version}으로 되돌리기 요청 | Ask to restore v{version} |
| artifact.revertPrompt | {title}을 v{version}으로 되돌려 줘 | Restore {title} to v{version} |
| artifact.evictedCannotRevert | 공간 확보로 삭제되어 비교하거나 되돌릴 수 없습니다 | Removed to free up space, so it can't be compared or restored |
| artifact.readOnlyCannotRevert | 읽기만 권한에서는 바꿀 수 없습니다 | Can't modify in Read only mode |
| artifact.exported | {name}을 downloads에 저장했습니다 | Saved {name} to downloads |
| artifact.openFolder | 폴더 열기 | Open folder |
| artifact.evicted | 공간 확보로 삭제됨 | Removed to free up space |
| artifact.tooLarge | 미리보기 크기 한도를 넘었습니다 | Too large to preview |

## 자동 감지 제안 (F3, M4)

| 키 | 한국어 | English |
| --- | --- | --- |
| discover.title | 내 CLI에서 스킬 {skills}개와 연결 {connectors}개를 찾았습니다 | Found {skills, plural, one {# skill} other {# skills}} and {connectors, plural, one {# connector} other {# connectors}} in your CLI tools |
| discover.titleWithPlugins | 내 CLI에서 확장 {count}개를 찾았습니다 ({summary}) | Found {count, plural, one {# extension} other {# extensions}} in your CLI tools ({summary}) |
| discover.titleSkillsOnly | 내 CLI에서 스킬 {skills}개를 찾았습니다 | Found {skills, plural, one {# skill} other {# skills}} in your CLI tools |
| discover.titleConnectorsOnly | 내 CLI에서 연결 {connectors}개를 찾았습니다 | Found {connectors, plural, one {# connector} other {# connectors}} in your CLI tools |
| discover.body | POOKA에 연동하면 모든 실행기에서 쓸 수 있습니다. 연결은 권한에 따라 허용을 묻습니다. 원본 파일은 바꾸지 않습니다. | Enable them in POOKA to use them with every runner. Connectors follow your permission level. Your original files won't change. |
| discover.countdown | {seconds}초 후 모두 연동합니다 | Enabling all in {seconds}s |
| discover.later | 나중에 | Not now |
| discover.details | 자세히 | Review |
| discover.now | 지금 연동 | Enable now |
| discover.instructionsOnly | 지침만 사용 | Instructions only |
| discover.result | {n}개 연동 · {m}개 실패 | Enabled {n} · {m} failed |
| discover.resultDetails | 자세히 | Details |
| discover.reason.missingFolder | 폴더 없음 | Folder not found |
| discover.reason.unreadable | 폴더를 읽을 수 없음 | Can't read folder |

## 외부 호출 승인과 결과 (F5, M5·M6)

> `read_web_page` 승인·로그인·결과 카드의 기존 문구(`읽을 브라우저`, `읽기 허용`, `동작과 읽기 허용`, `로그인 완료 · 다시 읽기`, `읽지 않고 계속`, `보낸 내용 보기`)는 `docs/specs/design-system.md:30`과 기존 `cli-page-request.tsx` 키를 그대로 재사용한다. 아래는 외부 연결(MCP), 2단계 로컬 도구, 공통 요청 순서·신뢰 링크 문구다.

| 키 | 한국어 | English |
| --- | --- | --- |
| call.title | {runner}가 "{connector}" 연결을 쓰려 합니다 | {runner} wants to use {connector} |
| call.localTitle | {runner}가 로컬 도구 "{tool}"를 쓰려 합니다 | {runner} wants to use the local tool {tool} |
| call.step | 요청 {current}/{total} | Request {current} of {total} |
| call.remote | 원격 · {host} | Remote · {host} |
| call.localConnector | 기기 안 연결 · {file} | Local connector · {file} |
| call.sending | 보낼 내용 | What will be sent |
| call.showAll / collapse | 전체 보기 / 접기 | Show all / Show less |
| call.realValues | 실제 값 {count}개가 들어갑니다. {seconds}초 안에 답하지 않으면 보내지 않습니다. | Includes {count, plural, one {# original value} other {# original values}}. If you don't respond within {seconds}s, nothing is sent. |
| call.noRealValues | 실제 값 없음. {seconds}초 안에 답하지 않으면 보내지 않습니다. | No original values. If you don't respond within {seconds}s, nothing is sent. |
| call.localTimeoutNote | {seconds}초 안에 답하지 않으면 실행하지 않습니다. | If you don't respond within {seconds}s, it won't run. |
| call.allow / deny | 허용 / 거부 | Allow once / Deny |
| call.trust | 이 연결 신뢰 | Trust this connector |
| call.result.done | {action}함 | Done: {action} |
| call.result.denied | 거부해서 보내지 않음 | Denied · nothing sent |
| call.result.deniedLocal | 거부해서 실행하지 않음 | Denied · not run |
| call.result.readOnlyBlocked | 읽기만 권한으로 차단됨 | Blocked in Read only mode |
| call.result.loginCancelled | 로그인하지 않아 보내지 않음 | Not signed in · nothing sent |
| call.result.configCancelled | 설정하지 않아 보내지 않음 | Setup cancelled · nothing sent |
| call.result.timeout | 시간 초과로 보내지 않음 | Timed out · nothing sent |
| call.result.timeoutLocal | 시간 초과로 실행하지 않음 | Timed out · not run |
| call.result.stopped | 중단됨 | Stopped |
| call.result.noResponse | 연결 응답 없음 | Connector isn't responding |
| call.result.noResponseDetail | 다음 호출 때 자동으로 다시 연결합니다. | POOKA will reconnect on the next call. |
| call.resultPseudonymized | 결과 가명처리됨 | Result pseudonymized |
| call.loginNeededFirst | "{connector}" 연결에 로그인해야 합니다 | Sign in to {connector} |
| call.loginNeeded | "{connector}" 연결에 다시 로그인해야 합니다 | Sign in to {connector} again |
| call.loginNeededDetail | 로그인하면 권한에 따라 요청을 이어갑니다. 로그인 정보는 이 기기의 키체인에 저장합니다. | After you sign in, POOKA continues this request according to your permission level. Your sign-in is stored in this device's keychain. |
| call.login | 로그인 | Sign in |
| call.configNeeded | "{connector}" 연결에 필요한 값을 입력해야 합니다 | Enter required values for {connector} |
| call.configNeededDetail | 입력한 값은 이 기기의 키체인에 저장하고, 권한에 따라 요청을 이어갑니다. | Values are stored in this device's keychain, and POOKA continues this request according to your permission level. |
| call.saveAndContinue | 저장하고 계속 | Save and continue |
| runner.unsupported | {runner} {version}은 확장을 쓸 수 없습니다 · 업데이트 필요 | {runner} {version} can't use extensions · Update required |
| runner.unsupportedGeneric | 이 실행기는 확장을 쓸 수 없습니다 · {reason} | This runner can't use extensions · {reason} |
| runner.update / switch | 업데이트 / 다른 실행기로 | Update / Switch runner |

## 설정 → 확장 (F4·F6·F7, M7·M8·M9)

| 키 | 한국어 | English |
| --- | --- | --- |
| ext.title | 확장 | Extensions |
| ext.lead | 스킬과 연결을 연동하면 모든 실행기에서 씁니다. 연결이 기기 밖으로 보내는 호출은 권한에 따라 허용을 묻습니다. | Enabled skills and connectors work with every runner. Calls that leave this device follow your permission level. |
| ext.defaultLevel | 권한 기본값 | Default permission level |
| ext.defaultLevelDesc | 새 대화는 이 수준으로 시작합니다. 실제 값을 보내는 호출은 어느 수준에서도 묻습니다. | New chats start at this level. Calls with original values always ask. |
| ext.add.check | 확인 | Check |
| ext.desc.more | 더 보기 | Show more |
| ext.desc.less | 접기 | Show less |
| discover.reason.importFailed | 가져오지 못함 | Couldn't import |
| ext.add.placeholder | 주소, 명령, 설정(JSON·TOML)을 붙여 넣거나 ZIP·폴더를 끌어다 놓으세요 | Paste a URL, command or config (JSON/TOML), or drop a ZIP file or folder |
| ext.add.invalid | 주소, 명령, 설정(JSON·TOML), ZIP·폴더 가운데 하나를 넣어 주세요. | Enter a URL, command, config (JSON/TOML), ZIP file or folder. |
| ext.add.httpBlocked | 원격 연결은 HTTPS 주소만 지원합니다. | Remote connectors require an HTTPS URL. |
| ext.add.duplicate | 이미 등록된 확장입니다. | This extension is already added. |
| ext.add.emptyPlugin | 가져올 수 있는 스킬이나 연결이 없습니다. | No importable skills or connectors were found. |
| ext.add.probeFailed | 연결 정보를 확인하지 못했습니다. 주소나 네트워크를 확인하고 다시 시도하세요. | Couldn't inspect the connector. Check the address or network and try again. |
| ext.add.loginCancelled | 로그인을 완료하지 않아 추가하지 않았습니다. | Sign-in wasn't completed, so nothing was added. |
| ext.add.multiSummary | {added}개 추가 · {skipped}개는 이미 있음 | Added {added} · {skipped} already added |
| ext.keychainUnavailable | 이 기기에서 안전 저장소를 사용할 수 없어 자격 증명을 저장할 수 없습니다. | Secure storage isn't available on this device, so credentials can't be saved. |
| ext.add.remote / local | 원격 연결 / 기기 안 연결 | Remote connector / Local connector |
| ext.add.count | 연결 {count}개 | {count, plural, one {# connector} other {# connectors}} |
| ext.add.canDo | 할 수 있는 일 | Tools |
| ext.add.more | 외 {count}개 | +{count} more |
| ext.add.sendsTo | 보내는 곳 | Sends data to |
| ext.add.sendsToUnknown | 알 수 없음 · 호출마다 확인 | Unknown · asks on every call |
| ext.add.permission | 허용 | Permission |
| ext.add.askEveryCall | 호출할 때마다 묻습니다 | Asks on every call |
| ext.add.needsValue | 필요한 값: {name} | Required: {name} |
| ext.add.add | 추가 | Add |
| ext.add.loginAndAdd | 로그인하고 추가 | Sign in and add |
| ext.add.loginToViewTools | 로그인 필요 · 로그인 후 도구 목록 확인 | Sign-in required · tools appear after sign-in |
| ext.add.retry | 다시 시도 | Try again |
| ext.plugin.drop | 놓으면 내용을 확인합니다 | Drop to review contents |
| ext.plugin.format | Claude 플러그인 형식 | Claude plugin format |
| ext.plugin.formatAgent | Agent Plugins 1.0 형식 | Agent Plugins 1.0 format |
| ext.plugin.formatAntigravity | Antigravity 플러그인 형식 | Antigravity plugin format |
| ext.plugin.formatMcpb | MCP 번들(.mcpb/.dxt) 형식 | MCP bundle (.mcpb/.dxt) format |
| ext.plugin.skipped | 가져오지 않는 것 | Won't be imported |
| ext.plugin.skippedNote | POOKA는 플러그인의 스킬과 연결만 씁니다. 훅과 실행 파일은 실행하지 않습니다. | POOKA uses only a plugin's skills and connectors. Hooks and executables never run. |
| ext.list.discovered | 발견됨 | Found |
| ext.list.connected | 연동됨 | Enabled |
| ext.list.disconnected | 연동 해제 | Disabled |
| ext.list.emptyConnected | 연동된 확장이 없습니다. 위 입력칸에 추가하거나 발견된 항목을 연동하세요. | No enabled extensions yet. Add one above or enable a found item. |
| ext.connect / connectAll | 연동 / 모두 연동 | Enable / Enable all |
| ext.menu.disconnect | 연동 해제 | Disable |
| ext.menu.remove | 삭제 | Remove |
| ext.menu.relogin | 다시 로그인 | Sign in again |
| ext.menu.configureKey | 키 설정 | Configure key |
| ext.menu.showContents | 구성 요소 보기 | View contents |
| ext.menu.tools | 도구 목록 보기 | View tools |
| ext.menu.trust / untrust | 신뢰 표시 / 신뢰 해제 | Mark as trusted / Remove trust |
| ext.kind.skill / connector / plugin | 스킬 / 연결 / 플러그인 | Skill / Connector / Plugin |
| ext.source.bundled | 동봉 | Built-in |
| ext.source.importedFrom | {path}에서 가져옴 | Imported from {path} |
| ext.status.available | 사용 가능 | Ready |
| ext.status.linked | 연결됨 | Connected |
| ext.status.trusted | 신뢰함 | Trusted |
| ext.status.loginNeeded | 로그인 필요 | Sign-in required |
| ext.status.configNeeded | 설정 필요 | Setup required |
| ext.status.missing | 찾을 수 없음 | Not found |
| ext.status.offline | 연결 끊김 | Can't connect |
| ext.runners.title | 실행기별 지원 | Runner support |
| ext.runners.all | 모두 사용 | Fully supported |
| ext.runners.needsUpdate | 업데이트 필요 · {version} | Update required · {version} |
| ext.runners.needsInstall | 설치 필요 | Install required |
| ext.runners.needsLogin | 로그인 필요 | Sign-in required |
| ext.runners.notConnected | 미연결 | Not connected |
| ext.runners.unsupported | 지원 안 함 · {reason} | Not supported · {reason} |

## 작성란 (F8·F9·F11, M10·M11·M14)

| 키 | 한국어 | English |
| --- | --- | --- |
| composer.placeholder | 답장하기… | Reply… |
| composer.slashHint | /로 스킬 지정 | Type / for skills |
| slash.skills / commands | 스킬 / 명령 | Skills / Commands |
| slash.empty | 일치하는 스킬이나 명령이 없습니다 | No matching skills or commands |
| slash.chipUnsupported | 이 실행기에서는 스킬을 쓸 수 없습니다 | Skills aren't supported with this runner |
| slash.chipUnavailable | 연동 해제되었거나 삭제된 스킬입니다 | This skill was disabled or removed |
| runnerPicker.title | 실행기 설정 | Runner settings |
| runnerPicker.extensions | 확장 {count}개 | {count, plural, one {# extension} other {# extensions}} |
| runnerPicker.textOnly | 글자만 | Text only |
| runnerPicker.needsUpdate | 확장을 쓰려면 업데이트 | Update to use extensions |
| workspace.menuTitle | 워크스페이스 · 이 대화 | Workspace · this chat |
| workspace.default | 기본 워크스페이스 | Default workspace |
| workspace.recent | 최근 워크스페이스 | Recent |
| workspace.chatCount | 대화 {count}개 | {count, plural, one {# chat} other {# chats}} |
| workspace.pick | 다른 폴더 고르기… | Choose folder… |
| workspace.open | 폴더 열기 | Open folder |
| workspace.changed | 워크스페이스를 "{name}"(으)로 바꿨습니다 | Workspace changed to {name} |
| workspace.changedDetail | 이 대화의 context·files·downloads를 옮겼습니다. 폴더의 기존 파일도 고칠 수 있고, 교체 전 원본은 files에 보관합니다. | Moved this chat's context, files and downloads. Existing files in the folder can be edited, and originals are backed up in files before they're replaced. |
| workspace.changedSharedDetail | 이 대화의 context와 작업 파일만 옮겼습니다. 공용 downloads와 다른 대화 파일은 원래 폴더에 남습니다. | Moved only this chat's context and working files. Shared downloads and other chats' files stay in the original folder. |
| workspace.noFilesYet | 아직 저장된 파일이 없습니다 | No saved files yet |
| workspace.missingFallback | 선택한 워크스페이스 폴더에 접근할 수 없어 기본 워크스페이스로 전환했습니다 | Couldn't access the selected workspace folder, so POOKA switched back to the default workspace |
| workspace.defaultInaccessible | 기본 워크스페이스에 접근할 수 없습니다 · 위치 변경 | Can't access the default workspace · Change location |
| workspace.forbiddenFolder | 이 폴더는 워크스페이스로 선택할 수 없습니다 | This folder can't be used as a workspace |
| workspace.undo | 되돌리기 | Undo |
| workspace.runningDisabled | 응답이 끝난 뒤 바꿀 수 있습니다 | You can change the workspace after the reply finishes |
| workspace.fileLocked | 파일이 다른 프로그램에서 열려 있어 바꿀 수 없습니다 | Can't update the file because it's open in another app |
| chatMenu.openFolder | 대화 폴더 열기 | Open chat folder |

## 설정 → 앱 정보와 저장 공간 (F10, M3)

| 키 | 한국어 | English |
| --- | --- | --- |
| storage.defaultWorkspace | 기본 워크스페이스 | Default workspace |
| storage.defaultWorkspaceDesc | 모든 대화의 기본값입니다. 대화마다 폴더를 만들고, 채팅의 📁 칩에서 대화별로 다른 폴더를 고를 수 있습니다. | Every chat gets its own folder here. To use a different folder for a chat, choose it from the 📁 chip. |
| storage.change | 변경 | Change |
| storage.files | files | files |
| storage.filesDesc | 작업 파일 · 가득 차면 오래 안 쓴 파일부터 자동으로 지웁니다 | Working files · when full, the least recently used are removed automatically |
| storage.limit | 상한 {size} | Limit: {size} |
| storage.limitDefault | 기본 10 GB · 변경 가능 | Default 10 GB |
| storage.protectedOverLimit | 보호 대상 파일만으로 files 상한을 넘었습니다. 상한을 늘려 주세요. | Protected files alone exceed your files limit. Raise the limit in settings. |
| storage.downloads | downloads | downloads |
| storage.downloadsDesc | 내보낸 최종본 · 자동으로 지우지 않음 | Your exported files · never removed automatically |
| storage.defaultWorkspaceRunningDisabled | 실행 중인 응답이 끝난 뒤 바꿀 수 있습니다 | You can change this after running replies finish |
| storage.moving | 워크스페이스를 옮기는 중… | Moving workspace… |
| storage.moveFailed | 옮기지 못했습니다. 원래 위치를 그대로 씁니다. | Couldn't move the workspace. POOKA is still using the original location. |
| storage.syncWarning.title | 동기화되는 폴더입니다 | This folder syncs to the cloud |
| storage.syncWarning.body | 이 폴더는 동기화되어 원본 파일이 기기 밖으로 나갈 수 있습니다. | Files here sync to the cloud, so your original files may leave this device. |
| storage.syncWarning.confirm | 이 폴더 사용 | Use anyway |
| storage.legacyCleaned | 예전 대화 폴더 {n}개를 정리했습니다(내보낸 파일 포함) | Cleaned up {n, plural, one {# old chat folder} other {# old chat folders}}, including exported files |
| storage.legacyCleanupRetry | 폴더 {n}개는 지우지 못해 다음 실행 때 다시 정리합니다 | Couldn't remove {n, plural, one {# folder} other {# folders}}. POOKA will try again next time it starts. |

## 원어민 검토

2026-12-11 Claude와 ChatGPT·Codex의 공식 도움말에서 현재 영어 문구를 확인하고, 영어 사용자에게 어색한 표현을 바꿨다.

### 다른 서비스가 쓰는 말 (2026-12-11 확인)

| 항목 | Claude | ChatGPT·Codex | 우리 선택 |
| --- | --- | --- | --- |
| 확장 모음 이름 | Customize → Plugins로 바뀌는 중, Connectors, Skills | Settings > Plugins (2026-07-09 Apps를 Plugin directory로 합침) | Extensions (PD-17). Plugin은 우리에게 가져오는 묶음 한 종류라 상위 이름으로 쓰지 않음 |
| 켜고 끄기 | 스킬은 "Toggle any skill on or off", 연결은 Connect / Disconnect | Enabled / Disabled by admin, Install plugin | Enable / Disable (PD-17) |
| 외부 호출 승인 | Allow once / Always allow / Deny | 도구별 Always ask / Allow read actions / … | **Allow once** / Deny. 매번 묻는 구조라 "once"를 붙여 뜻을 분명히 함 |
| 권한 단계 | Claude Code: Manual · Accept edits · Plan · Auto · Bypass permissions | Codex: Ask for approval · Approve for me · Full access · Custom; 샌드박스 read-only | Read only · Always ask · Auto · Auto for trusted connectors · Auto for all. 두 제품 모두 이름이 "permission mode"라서 칩 이름을 Permissions로 |
| 커스텀 연결 추가 | Add custom connector, Sign in now / Sign in when needed | Create (as a plugin) | Add / Sign in and add. 우리 안은 로그인을 처음 쓸 때로 미룰 수 있어 Claude의 "Sign in when needed"와 같은 생각 |
| 결과물 버전 | saves a new version, Undo, version history | 버전 화살표, Show changes | Versions / Compare / Ask to restore v1 |
| 폴더 | project folder, Add folder | current workspace | Workspace / Choose folder… |

출처: claude.com/docs/connectors (getting-started, custom/add-unlisted), code.claude.com/docs/en/desktop, code.claude.com/docs/en/permission-modes, support.claude.com 12512180·17153992, help.openai.com 11487775·20001256·12584461·9930697·20001066, learn.chatgpt.com/codex/permission-modes. 승인 카드 제목 형식("X wants to use Y")은 두 제품 문서에서 확인하지 못했다.

### 바꾼 것과 이유

| 이전 | 이후 | 이유 |
| --- | --- | --- |
| Connect / Connected (스킬·연결 공통) | Enable / Enabled / Disabled | PD-17. 스킬은 연결하는 대상이 아니다. Connected는 원격 로그인 상태에만 남김 |
| Review level | Permissions / Permission level | 영어권 사용자는 이 기능을 permission mode로 안다. "review"는 문서 검토로 읽힌다 |
| Real value | Original value | "real value"는 "실제 가치"로도 읽힌다. pseudonym의 짝으로 original이 자연스럽다 |
| Ask every time | Always ask | 메뉴 항목 이름은 짧은 동사구가 자연스럽다 |
| Allow | Allow once | 매번 묻는 구조임을 버튼에서 보이게 함 (Claude와 같음) |
| Open panel / Collapse panel | Show panel / Hide panel | 토글 버튼은 Show/Hide 짝이 표준 |
| Exit compare | Exit comparison | compare는 명사로 쓰지 않는다 |
| Later / Details / Connect now | Not now / Review / Enable now | 제안 카드의 표준 버튼 말 |
| {action} done | Done: {action} | 동사가 앞에 오면 action 문구가 어색해진다 |
| On-device connector | Local connector | 업계 표준 말(local MCP server) |
| What it can do | Tools | 목록 머리로 짧게 |
| and {count} more | +{count} more | 줄 안에서 짧게 |
| Available / Linked / Offline | Ready / Connected / Can't connect | Available은 "설치 가능"으로 읽힘. Offline은 사용자 쪽 네트워크 문제로 읽힘 |
| Built in | Built-in | 형용사는 붙임표 |
| Not imported | Won't be imported | 가져오기 전 미리보기라 미래형 |
| Choose another folder… | Choose folder… | 메뉴 항목은 짧게 |
| Use this folder (동기화 경고) | Use anyway | 경고를 넘어가는 확인 버튼의 표준 말 |
| Switch to Auto for all? 확인 버튼 "Auto for all" | Switch | 대화상자 제목에 이미 이름이 있어 동사만 |

### 확인할 점

- 폴더 이름 `context`, `files`, `downloads`는 두 언어에서 영어 그대로 둔다(파일 시스템 경로라 번역하지 않음).
- 영어 문구는 기존 `messages/en.json`의 어조(짧은 문장, 마침표 있음)를 따랐다. 출시 전에 영어 원어민 사람 검토를 한 번 더 받는다.
