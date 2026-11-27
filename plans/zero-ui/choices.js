"use strict";

window.ZeroChoices = (() => {
  const proposedAmount = 15000;
  const number = value => value.toLocaleString("ko-KR");
  const modelNames = { "Claude Code": "Claude Opus 5.5", "Codex CLI": "GPT-6.2 Astra" };
  const samplePhone = "[PII:TEL_000000000001_01]";
  const cliSamples = [
    { prompt: "연락처 " + samplePhone + "을 공지에서 찾아줘.", reply: "공지의 담당자 연락처는 " + samplePhone + "입니다." },
    { prompt: samplePhone + "을 포함해 회신 안내를 한 줄로 써줘.", reply: "견적을 확인한 뒤 " + samplePhone + "으로 회신해 주세요." },
    { prompt: "담당자 연락처 " + samplePhone + "을 목록에 넣어줘.", reply: "담당자 연락처 · " + samplePhone }
  ];

  function element(tag, text, className) {
    const item = document.createElement(tag);
    if (text) item.textContent = text;
    if (className) item.className = className;
    return item;
  }

  function button(text, action, primary = false) {
    const item = element("button", text, primary ? "primary" : "secondary");
    item.type = "button";
    item.addEventListener("click", action);
    return item;
  }

  function actions(...buttons) {
    const row = element("div", "", "choice-actions");
    row.append(...buttons);
    return row;
  }

  function detail(title) {
    const item = element("details");
    item.append(element("summary", title));
    return item;
  }

  function facts(rows) {
    const list = element("dl", "", "choice-facts");
    for (const [label, value] of rows) {
      const row = element("div");
      row.append(element("dt", label), element("dd", value));
      list.append(row);
    }
    return list;
  }

  function finish(ui, message, meta) {
    ui.save();
    ui.chat();
    ui.say(message, meta);
  }

  function documents(ui) {
    const record = ui.room.document;
    if (record?.pending) return review(ui);
    if (record) return representative(ui);
    const content = element("div", "", "choice-content");
    content.append(
      facts([["기준표", "master.xlsx"], ["근거 자료", "notice.hwpx · 견적 변경 공지"]]),
      actions(button("예시 자료로 검토", () => {
        ui.room.document = { versions: [12000], pending: true };
        ui.save();
        ui.say("견적액 변경안을 준비했어요. master.xlsx의 B4와 공지 원문을 확인하세요.", { action: "document" });
        review(ui);
      }, true), button("취소", ui.chat))
    );
    ui.choose("검토할 자료", content);
  }

  function review(ui) {
    const record = ui.room.document;
    const current = record.versions.at(-1);
    const content = element("div", "", "choice-content");
    const source = detail("원문 근거");
    source.append(element("p", "notice.hwpx · 표 2행 2열"), element("blockquote", "가상거래처 · 견적액 15000"));
    content.append(
      element("p", "master.xlsx · Sheet1!B4 · 견적액"),
      element("strong", number(current) + " → " + number(proposedAmount), "choice-summary"),
      source,
      actions(button("이 버전 확정", () => {
        if (!record.pending) return;
        record.pending = false;
        record.versions.push(proposedAmount);
        finish(ui, "대표 파일을 master.xlsx v" + record.versions.length + "로 확정했어요. B4 견적액은 15,000입니다.", { action: "document" });
      }, true), button("보류", () => {
        finish(ui, "변경안을 보류했어요. 대표 파일은 v" + record.versions.length + "이고 이 방에서 이어서 검토할 수 있어요.", { action: "document" });
      }))
    );
    ui.choose("변경안 검토", content);
  }

  function representative(ui) {
    const record = ui.room.document;
    const versions = record.versions;
    const current = versions.at(-1);
    const content = element("div", "", "choice-content");
    content.append(
      element("strong", "master.xlsx · v" + versions.length, "choice-summary"),
      facts([["대상 셀", "Sheet1!B4 · 견적액 " + number(current)]])
    );
    if (versions.length > 1) {
      const history = detail("이전 버전");
      for (let i = versions.length - 2; i >= 0; i--) {
        history.append(button("v" + (i + 1) + " · " + number(versions[i]) + " 복원", () => restore(ui, i)));
      }
      content.append(history);
    }
    if (current !== proposedAmount) {
      content.append(button("변경안 다시 보기", () => {
        record.pending = true;
        ui.save();
        review(ui);
      }));
    }
    content.append(actions(button("채팅으로", ui.chat)));
    ui.choose("현재 대표 파일", content);
  }

  function restore(ui, index) {
    const record = ui.room.document;
    const count = record.versions.length;
    const value = record.versions[index];
    const content = element("div", "", "choice-content");
    content.append(
      element("p", "v" + (index + 1) + "의 B4 견적액 " + number(value) + "을 새 대표 버전에 적용합니다."),
      actions(button("이 버전으로 복원", () => {
        if (record.versions.length !== count) return;
        record.versions.push(value);
        finish(ui, "v" + (index + 1) + "의 내용을 복원했어요. 현재 대표 파일은 master.xlsx v" + record.versions.length + "입니다.", { action: "document" });
      }, true), button("취소", () => representative(ui)))
    );
    ui.choose("대표 파일 복원", content);
  }

  function selectField(title, options, initial) {
    const label = element("label", title);
    const select = element("select");
    for (const value of options) select.append(element("option", value));
    select.value = initial;
    label.append(select);
    return { label, select };
  }

  function external(ui, text) {
    const previous = Array.isArray(ui.room.cliExampleTurns)
      ? ui.room.cliExampleTurns.filter(id => Number.isInteger(id) && id >= 0 && id < cliSamples.length).slice(-3)
      : [];
    const sampleId = ((previous.at(-1) ?? -1) + 1) % cliSamples.length;
    const sample = cliSamples[sampleId];
    const content = element("div", "", "choice-content");
    const runner = selectField("실행기", Object.keys(modelNames), /claude|클로드/i.test(text) ? "Claude Code" : "Codex CLI");
    const effort = selectField("노력 수준", ["낮음", "보통", "높음"], "보통");
    const scope = selectField("예시 범위", ["이번 합성 문장만", "최근 합성 대화 최대 3턴 포함"], "이번 합성 문장만");
    const summary = element("p", "", "choice-summary");
    const scopeSummary = element("p");
    const history = element("div");
    history.setAttribute("aria-live", "polite");
    const update = () => {
      summary.textContent = "실행기 예시 · " + runner.select.value + " · " + modelNames[runner.select.value] + " · 노력 " + effort.select.value;
      const includeHistory = scope.select.selectedIndex === 1;
      scopeSummary.textContent = "범위 · " + scope.select.value + (includeHistory ? " (현재 " + previous.length + "턴)" : "");
      history.replaceChildren();
      if (!includeHistory) return;
      if (!previous.length) {
        history.append(element("p", "이 방에는 이전 합성 대화가 없어 이번 발신 예시 한 문장만 포함합니다."));
        return;
      }
      const list = element("ol");
      for (const id of previous) {
        const turn = element("li");
        turn.append(facts([["요청", cliSamples[id].prompt], ["응답", cliSamples[id].reply]]));
        list.append(turn);
      }
      history.append(element("p", "함께 보내는 이전 합성 대화"), list);
    };
    const fields = detail("옵션 변경");
    const grid = element("div", "", "choice-options");
    grid.append(runner.label, effort.label, scope.label);
    fields.append(grid);
    grid.addEventListener("change", update);
    update();
    const source = detail("합성 원문 보기");
    source.append(element("p", sample.prompt.replace(samplePhone, "010-0000-0000")));
    content.append(summary, scopeSummary,
      facts([["발신 예시", sample.prompt]]), source, fields, history,
      element("p", "입력한 문장은 이 방에 남습니다. 아래 선택은 합성 예시의 동의만 기록하며 외부 호출은 0건입니다."),
      actions(button("이번만 예시 전송", () => {
        ui.room.cliExampleTurns = [...previous, sampleId].slice(-3);
        finish(ui, runner.select.value + " · " + effort.select.value + " · " + scope.select.value + " 조건으로 합성 예시의 동의를 기록했어요. 외부 호출은 0건입니다.\n합성 응답 · " + sample.reply);
      }, true), button("취소", () => finish(ui, "합성 예시 전송을 취소했어요.")))
    );
    ui.choose("이번 전송 선택", content);
  }

  function handle(ui, text) {
    if (/\b(?:CLI|Codex|Claude)\b|코덱스|클로드|외부\s*(?:모델|실행기|전송)/i.test(text)) {
      external(ui, text);
      return true;
    }
    if (/엑셀|Excel|한글\s*공지|HWPX?|xlsx|대표\s*파일|현황표|변경안\s*(?:검토|확인|확정)|문서\s*(?:작업|검토|확인|확정|승인|복원|선택)|견적(?:액|서)?\s*(?:변경|수정)/i.test(text)) {
      documents(ui);
      return true;
    }
    return false;
  }

  return { documents, external, handle };
})();
