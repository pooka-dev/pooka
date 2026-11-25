"use strict";

window.ZeroSchedule = (() => {
  const weekdays = "일월화수목금토";
  const example = "거래처 공지에서 11월 납품일이 어떻게 바뀌었는지 알려줘.";
  const resultText = "한빛테크의 11월 정기 납품 1건이 11월 28일에서 12월 5일로 변경됐습니다.";

  function element(tag, text, className) {
    const node = document.createElement(tag);
    if (text) node.textContent = text;
    if (className) node.className = className;
    return node;
  }

  function button(text, action, primary = false) {
    const node = element("button", text, primary ? "primary" : "secondary");
    node.type = "button";
    node.addEventListener("click", action);
    return node;
  }

  function cadence(repeat) {
    if (repeat === "daily") return "매일";
    return /^[0-6]$/.test(repeat) ? "매주 " + weekdays[Number(repeat)] + "요일" : "";
  }

  function when(schedule) {
    return [cadence(schedule.repeat), schedule.time].filter(Boolean).join(" ");
  }

  function nextDue(schedule) {
    // Compute the next occurrence in Seoul even when the viewer runs in another time zone.
    const seoul = new Date(Date.now() + 9 * 3600 * 1000);
    const [hour, minute] = schedule.time.split(":").map(Number);
    const due = new Date(seoul);
    due.setUTCHours(hour, minute, 0, 0);
    if (due <= seoul) due.setUTCDate(due.getUTCDate() + 1);
    if (schedule.repeat !== "daily") {
      const days = (Number(schedule.repeat) - due.getUTCDay() + 7) % 7;
      due.setUTCDate(due.getUTCDate() + days);
    }
    return (due.getUTCMonth() + 1) + "월 " + due.getUTCDate() + "일 (" + weekdays[due.getUTCDay()] + ") " + schedule.time;
  }

  function complete(draft) {
    return Boolean(draft && !draft.unsupported && cadence(draft.repeat) &&
      /^([01]\d|2[0-3]):[0-5]\d$/.test(draft.time) && draft.prompt.trim());
  }

  function sampleTask(prompt) {
    const normalized = prompt.replace(/[.!?。\s]/g, "");
    return normalized === example.replace(/[.!?。\s]/g, "") || normalized === "납품일변경확인";
  }

  function store(ui, draft) {
    const room = ui.room;
    if (!complete(draft) || room.schedules.some(rule => rule.id === draft.id)) return false;
    room.schedules.unshift({
      id: draft.id, prompt: draft.prompt.trim(), repeat: draft.repeat, time: draft.time, paused: false, ran: false,
    });
    room.lastWork = draft.prompt.trim();
    ui.save();
    return true;
  }

  function edit(ui, draft, proposalMode) {
    const form = element("form", "", "schedule-form");
    const timing = element("fieldset");
    timing.append(element("legend", "예약 시간"));
    const fields = element("div", "", "time-fields");
    const repeat = element("select");
    repeat.setAttribute("aria-label", "반복 주기");
    const values = (draft.repeat ? [] : [""]).concat(["daily", "1", "2", "3", "4", "5", "6", "0"]);
    for (const value of values) repeat.add(new Option(cadence(value) || "반복 주기 선택", value));
    repeat.value = draft.repeat;
    repeat.required = true;
    const time = element("input");
    time.type = "time";
    time.setAttribute("aria-label", "예약 시각 (서울)");
    time.value = draft.time;
    time.required = true;
    fields.append(repeat, time);
    timing.append(fields);
    const label = element("label", "프롬프트");
    const prompt = element("textarea");
    prompt.rows = 2;
    prompt.required = true;
    prompt.value = draft.prompt;
    label.append(prompt);
    const actions = element("div", "", "actions");
    const submit = element("button", proposalMode ? "수정 적용" : "예약 저장", "primary");
    submit.type = "submit";
    actions.append(submit, button("돌아가기", () => proposalMode ? showProposal(ui) : open(ui)));
    form.append(timing, label, actions);
    prompt.addEventListener("input", () => prompt.setCustomValidity(""));
    if (!proposalMode) {
      const remember = () => {
        ui.room.scheduleDraft = { id: draft.id, repeat: repeat.value, time: time.value, prompt: prompt.value };
        ui.save();
      };
      form.addEventListener("input", remember);
      form.addEventListener("change", remember);
    }
    form.addEventListener("submit", event => {
      event.preventDefault();
      if (!prompt.value.trim()) {
        prompt.setCustomValidity("프롬프트를 입력하세요.");
        prompt.reportValidity();
        return;
      }
      const updated = { id: draft.id, repeat: repeat.value, time: time.value, prompt: prompt.value.trim() };
      if (proposalMode) {
        if (ui.room.proposal?.id !== draft.id) return;
        ui.room.proposal = updated;
        ui.save();
        showProposal(ui);
      } else if (store(ui, updated)) {
        ui.room.scheduleDraft = null;
        ui.save();
        ui.say(when(updated) + "에 ‘" + updated.prompt + "’ 작업을 예약했어요.");
        open(ui);
      }
    });
    if (proposalMode) ui.choose("예약 수정", form);
    else ui.display("새 예약", form);
  }

  function confirm(ui, id) {
    const draft = ui.room.proposal;
    if (!draft || draft.id !== id || !complete(draft)) return;
    ui.room.proposal = null;
    if (store(ui, draft)) ui.say(when(draft) + "에 ‘" + draft.prompt + "’ 작업을 예약했어요.");
    ui.save();
    ui.chat();
  }

  function cancel(ui, id) {
    if (ui.room.proposal?.id !== id) return;
    ui.room.proposal = null;
    ui.save();
    ui.say("예약 제안을 취소했어요.");
    ui.chat();
  }

  function showProposal(ui) {
    const draft = ui.room.proposal;
    if (!draft) return;
    const card = element("div", "", "schedule-proposal");
    card.append(element("strong", when(draft) || "예약 시간 미정"), element("p", draft.prompt || "작업 내용 미정"));
    if (!complete(draft)) {
      const missing = [!draft.repeat && "반복 주기", !draft.time && "시각", !draft.prompt && "프롬프트"].filter(Boolean);
      card.append(element("p", draft.unsupported || "추가로 정할 항목 · " + missing.join(", "), "muted"));
    }
    const actions = element("div", "", "actions");
    if (complete(draft)) actions.append(button("예약 확정", () => confirm(ui, draft.id), true));
    actions.append(button("수정", () => edit(ui, draft, true)), button("취소", () => cancel(ui, draft.id)));
    card.append(actions);
    ui.choose("예약 제안", card);
  }

  function handle(ui, text) {
    const previous = ui.room.proposal;
    const command = text.replace(/[.!?。\s]/g, "");
    if (/^(?:스케[줄쥴](?:목록)?|예약목록)(?:[을를]?(?:보기|보여줘|열어줘))?$/.test(command)) {
      ui.schedule();
      return true;
    }
    if (previous && /^(?:예약(?:제안)?)?취소(?:해줘)?$/.test(command)) {
      cancel(ui, previous.id);
      return true;
    }
    if (previous && /^(?:이대로예약해줘|예약확정|확정해줘)$/.test(command)) {
      if (complete(previous)) confirm(ui, previous.id);
      else showProposal(ui);
      return true;
    }
    const request = text.replace(/스케[줄쥴](?:에|로|을)?\s*(?:(?:추가|등록|설정)해|걸어|잡아|만들어)\s*(?:줘|주세요)[.!\s]*$/, "예약해줘");
    const intent = window.PookaScheduleIntent.interpret(request, ui.room.lastWork || "", previous);
    if (intent.kind !== "draft") return false;
    ui.room.proposal = { ...intent, id: previous?.id || crypto.randomUUID() };
    ui.save();
    showProposal(ui);
    return true;
  }

  function openResult(ui, id) {
    const rule = ui.room.schedules.find(item => item.id === id && item.ran);
    if (!rule) return;
    const card = element("div", "", "schedule-result");
    card.append(element("p", rule.prompt), element("p", resultText));
    const details = element("details");
    details.append(element("summary", "방문 화면 2장"));
    const visits = element("ol", "", "visits");
    for (const [file, name] of [["01-notices.png", "공지 목록"], ["02-notice.png", "납품 일정 변경 공지"]]) {
      const item = element("li");
      const link = element("a");
      link.href = "../schedule-prompt-result/visits/" + file;
      link.target = "_blank";
      link.rel = "noopener";
      link.setAttribute("aria-label", name + " 원본을 새 탭에서 열기");
      const image = element("img");
      image.src = link.href;
      image.alt = name;
      image.width = 275;
      image.height = 170;
      link.append(image, element("span", name));
      item.append(link);
      visits.append(item);
    }
    details.append(visits);
    card.append(details, button("채팅으로 돌아가기", () => ui.chat()));
    ui.choose("스케줄 결과 · 예시", card);
  }

  function open(ui) {
    const area = element("div", "", "schedule-list");
    area.append(button("새 예약", () => edit(ui, ui.room.scheduleDraft || {
      id: crypto.randomUUID(), repeat: "daily", time: "09:00", prompt: "",
    }, false), true));
    if (!ui.room.schedules.length) area.append(element("p", "이 방에 저장된 스케줄이 없습니다.", "muted"));
    for (const rule of ui.room.schedules) {
      const row = element("article", "", "schedule-row");
      row.append(element("strong", when(rule)), element("p", rule.prompt));
      row.append(element("small", rule.paused ? "일시정지" : "다음 실행 " + nextDue(rule) + " · 서울", "muted"));
      const actions = element("div", "", "actions");
      if (rule.ran) actions.append(button("결과 보기", () => ui.result(rule.id)));
      else if (!rule.paused && sampleTask(rule.prompt)) {
        actions.append(button("예시 실행", () => {
          if (rule.ran || rule.paused) return;
          rule.ran = true;
          ui.save();
          ui.say(resultText, { resultId: rule.id });
          ui.result(rule.id);
        }));
      }
      actions.append(button(rule.paused ? "다시 시작" : "일시정지", () => {
        rule.paused = !rule.paused;
        ui.save();
        open(ui);
      }));
      row.append(actions);
      area.append(row);
    }
    ui.display("스케줄", area);
  }

  return { open, handle, showProposal, openResult };
})();
