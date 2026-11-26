(() => {
  "use strict";

  const agents = ["Claude Code", "Codex"];
  const defaults = {
    preferred: "Claude Code",
    enabled: { "Claude Code": true, Codex: true },
    approved: false,
    extraMask: false,
    localModel: "",
    catchUp: false,
    tray: true,
    quota: 1024,
    folder: "문서 / pooka",
    checkedAt: ""
  };
  let settingsSection = "agents";

  function state() {
    const current = window.ui.state;
    for (const [key, value] of Object.entries(defaults)) {
      if (current[key] === undefined) current[key] = typeof value === "object" ? { ...value } : value;
    }
    return current;
  }

  function settingsRow(title, help, control) {
    return `<div class="ctl-row"><div><strong>${title}</strong><small>${help}</small></div>${control}</div>`;
  }

  function switchInput(key, label, checked) {
    return `<input type="checkbox" role="switch" class="ctl-switch" data-ctl-setting="${key}"
      aria-label="${label}" ${checked ? "checked" : ""}>`;
  }

  function selectInput(key, label, value, choices) {
    return `<select class="ctl-select" data-ctl-setting="${key}" aria-label="${label}">
      ${choices.map(([v, name]) => `<option value="${v}" ${String(value) === v ? "selected" : ""}>${name}</option>`).join("")}
    </select>`;
  }

  function section(name, label, summary, content) {
    const expanded = settingsSection === name;
    return `<section class="ctl-section">
      <button type="button" class="ctl-section-head" aria-expanded="${expanded}"
        aria-controls="ctl-${name}" data-action="ctl-section" data-section="${name}">
        <span>${label}</span><span class="ctl-summary">${summary}</span><span class="ctl-chevron" aria-hidden="true"></span>
      </button>
      <div class="ctl-section-body" id="ctl-${name}" ${expanded ? "" : "hidden"}>${content}</div>
    </section>`;
  }

  function settingsContent() {
    const s = state();
    const enabled = agents.filter(agent => s.enabled[agent]);
    const agentRows = agents.map(agent => settingsRow(agent, "설치됨 · 계정 준비됨", switchInput(agent, agent + " 사용", s.enabled[agent]))).join("");
    const preference = enabled.length
      ? selectInput("preferred", "채팅 우선 실행기", s.preferred, enabled.map(agent => [agent,agent]))
      : '<span class="ctl-faded">활성 실행기 없음</span>';
    const agentSection = agentRows
      + settingsRow("채팅 우선 실행기", "다음에 보낼 메시지부터 적용합니다.", preference)
      + settingsRow("문서용 로컬 모델", "기기에서 문서를 검토할 때 사용합니다.", selectInput("localModel", "문서용 로컬 모델", s.localModel, [["","사용 안 함"],["local","기기 모델 (예시)"]]))
      + settingsRow("브라우저", "예약한 웹페이지를 읽습니다.", '<span class="ctl-value">ego-lite · 준비됨</span>')
      + `<div class="ctl-check"><small>${s.checkedAt ? "예시 상태 확인 " + s.checkedAt : "설치·로그인 상태 예시"}</small><button type="button" class="ctl-btn" data-action="ctl-check">설치 상태 다시 확인</button></div>`;
    const privacy = settingsRow("기본 가림 검사", "외부로 보낼 때 연락처·이메일·방 지정어를 검사합니다.", '<span class="ctl-value">켜짐</span>')
      + settingsRow("한국어 추가 검사", "이름·기관 등 자유 서술에 대한 CPU 검사를 더합니다.", switchInput("extraMask", "한국어 추가 검사", s.extraMask))
      + settingsRow("자동 권한", "선택한 자료의 로컬 읽기·비교·초안 작성까지 허용합니다.", '<span class="ctl-value">AUTO</span>')
      + '<p class="ctl-note">외부로 보낼 때는 목적지와 범위를 확인합니다. 파일 변경은 셀을 확인하고 확정해야 적용됩니다.</p>';
    const storage = settingsRow("지난 예약 자동 실행", "앱을 다시 열면 놓친 예약마다 한 번 확인합니다.", switchInput("catchUp","지난 예약 자동 실행",s.catchUp))
      + settingsRow("창을 닫아도 예약 계속", "앱이 트레이에 있는 동안 실행합니다.", switchInput("tray","창을 닫아도 예약 계속",s.tray))
      + settingsRow("저장 한도", "예시 사용량 128 MiB", selectInput("quota","기기 저장 한도",s.quota,[["512","512 MiB"],["1024","1 GiB"],["2048","2 GiB"]]))
      + settingsRow("기본 작업폴더", "파일을 열거나 저장할 때 시작할 위치입니다.", selectInput("folder","기본 작업폴더 예시",s.folder,[["문서 / pooka","문서 / pooka"],["문서 / 구매팀","문서 / 구매팀"],["다운로드","다운로드"]]));
    return `<div data-ctl-panel="settings" class="ctl-settings">
      ${section("agents","에이전트와 브라우저",s.preferred ? s.preferred+" 우선" : "에이전트 꺼짐",agentSection)}
      ${section("privacy","개인정보와 권한","AUTO",privacy)}
      ${section("storage","예약과 저장",s.catchUp ? "지난 예약 자동 확인" : "지난 예약 수동 확인",storage)}
    </div>`;
  }

  function openSettings(opener) {
    settingsSection = "agents";
    window.ui.modal("기기 설정", settingsContent(), opener);
  }

  function downloadLink(version, label) {
    const file = "납품현황-v" + version + ".xlsx";
    return `<a class="ctl-btn" href="samples/${file}" download="${file}">${label}</a>`;
  }

  function documentContent() {
    const approved = state().approved;
    return `<div class="ctl-doc" data-ctl-panel="document">
      <div class="ctl-file-line"><span class="ctl-file-icon" aria-hidden="true">X</span><div><h3>납품현황.xlsx</h3><small>납품 일정 시트 · 셀 C12</small></div><span class="ctl-doc-state">${approved ? "확정본 v2" : "변경안 1건"}</span></div>
      <div class="ctl-sheet-wrap"><table class="ctl-sheet" aria-label="납품 일정 시트 일부"><thead><tr><th></th><th scope="col">A</th><th scope="col">B</th><th scope="col">C</th></tr></thead>
        <tbody><tr class="ctl-column-titles"><th scope="row">9</th><td>거래처</td><td>품목</td><td>납품일</td></tr>
        <tr><th scope="row">10</th><td>새롬상사</td><td>운송 자재</td><td>11월 25일</td></tr>
        <tr><th scope="row">11</th><td>도담유통</td><td>포장 상자</td><td>11월 26일</td></tr>
        <tr><th scope="row">12</th><td>한빛테크</td><td>조립 부품</td><td class="ctl-active-cell">${approved ? "12월 2일" : "11월 27일"}</td></tr>
        <tr><th scope="row">13</th><td>가온물류</td><td>완충재</td><td>12월 3일</td></tr></tbody></table>
      </div>
      <div class="ctl-diff"><span>${approved ? "확정한 변경" : "제안한 변경"}</span><del>11월 27일</del><span class="ctl-arrow" aria-hidden="true">→</span><strong>12월 2일</strong></div>
      <details class="ctl-source"><summary>근거 · 납기 변경 안내.hwpx</summary><blockquote>조립 부품의 납품일을 11월 27일에서 12월 2일로 변경합니다.</blockquote><small>추출한 내용 · 본문 첫 문단</small></details>
      <div class="ctl-doc-actions">
        ${approved
          ? downloadLink(2,"확정본 v2 다운로드")
          : '<button type="button" data-action="ctl-approve" class="ctl-btn ctl-primary">이 버전 확정</button>'}
        ${downloadLink(1,approved ? "이전 v1 다운로드" : "현재 v1 다운로드")}
        ${approved ? "" : '<button type="button" class="ctl-text" data-action="ctl-later">나중에 검토</button>'}
      </div>
    </div>`;
  }

  function openDocument(opener) {
    window.ui.inspect("문서 검토", documentContent(), opener);
  }

  function updatePanel(root, html, focusSelector) {
    const holder = document.createElement("template");
    holder.innerHTML = html.trim();
    const replacement = holder.content.firstElementChild;
    root.replaceWith(replacement);
    if (focusSelector) replacement.querySelector(focusSelector)?.focus();
  }

  function click(action, el) {
    const panel = el.closest("[data-ctl-panel]");
    if (!panel) return;
    const s = state();
    if (action === "ctl-section") {
      settingsSection = settingsSection === el.dataset.section ? "" : el.dataset.section;
      updatePanel(panel, settingsContent(), `[data-section="${el.dataset.section}"]`);
    } else if (action === "ctl-check") {
      s.checkedAt = new Date().toLocaleTimeString("ko-KR", { hour: "2-digit", minute: "2-digit" });
      updatePanel(panel, settingsContent(), '[data-action="ctl-check"]');
      window.ui.toast("예시 실행기 상태를 다시 확인했습니다.");
    } else if (action === "ctl-later") {
      window.ui.close();
      window.ui.toast("변경안을 이 대화에 보관했습니다.");
    } else if (action === "ctl-approve" && !s.approved) {
      s.approved = true;
      window.ui.refresh();
      updatePanel(panel, documentContent(), ".ctl-doc-actions a");
      window.ui.toast("납품현황.xlsx v2를 확정했습니다.");
    }
  }

  document.addEventListener("change", event => {
    const el = event.target;
    const key = el.dataset.ctlSetting;
    if (!key || !el.closest("[data-ctl-panel]")) return;
    const s = state();
    if (agents.includes(key)) {
      s.enabled[key] = el.checked;
      if (!s.enabled[s.preferred]) s.preferred = agents.find(agent => s.enabled[agent]) || "";
    } else if (key === "preferred" && s.enabled[el.value]) {
      s.preferred = el.value;
    } else if (["extraMask","catchUp","tray"].includes(key)) {
      s[key] = el.checked;
    } else if (key === "quota") {
      s.quota = Number(el.value);
    } else if (["localModel","folder"].includes(key)) {
      s[key] = el.value;
    }
    if (agents.includes(key) || key === "preferred") window.ui.refresh();
    updatePanel(el.closest("[data-ctl-panel]"), settingsContent(), `[data-ctl-setting="${key}"]`);
  });

  window.pookaControls = { openSettings, openDocument, click, defaults };
})();
