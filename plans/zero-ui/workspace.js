"use strict";

const sample = "거래처 공지에서 11월 납품일이 어떻게 바뀌었는지 알려줘.";
const storageKey = "pooka.zero-ui.prototype.v1";
const get = id => document.getElementById(id);
function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (className) node.className = className;
  return node;
}
function action(label, fn, style = "text-btn") {
  const btn = el("button", label, style);
  btn.type = "button";
  btn.addEventListener("click", fn);
  return btn;
}
function newRoom(name) {
  return { name, turns: [], schedules: [], proposal: null, lastWork: "", draft: "" };
}
const first = newRoom("거래처 공지");
first.lastWork = sample;
first.turns = [
  { role: "user", text: sample },
  { role: "assistant", text: "한빛테크의 납품일이 12월 5일로 바뀌었어요.", source: true }
];
let state = { active: "notices", rooms: { notices: first, notes: newRoom("개인 메모") } };
try {
  const saved = JSON.parse(sessionStorage.getItem(storageKey));
  if (saved?.rooms?.[saved.active]?.turns) state = saved;
} catch { /* Direct file previews can run without browser storage. */ }
const room = () => state.rooms[state.active];
function save() {
  try { sessionStorage.setItem(storageKey, JSON.stringify(state)); } catch { /* Keep the open tab usable. */ }
}
const dialog = get("choice");
let opener;
function closeChoice() {
  if (dialog.open) dialog.close();
}
function choose(title, node) {
  if (!dialog.open) opener = document.activeElement;
  get("choice-title").textContent = title;
  get("choice-body").replaceChildren(node);
  if (!dialog.open) dialog.showModal();
  get("choice-title").focus();
}
dialog.addEventListener("close", () => {
  if (!dialog.open) {
    const fallback = get("chat-pane").hidden ? get("schedule-heading") : get("message");
    (opener?.isConnected && opener.getClientRects().length ? opener : fallback).focus({ preventScroll: true });
  }
});
get("dismiss").addEventListener("click", closeChoice);

function showSource() {
  const area = el("div", "", "source");
  area.append(el("p", "한빛테크 파트너 포털 · 납품관리팀", "muted"),
    el("blockquote", "11월 정기 납품 1건의 납품일을 11월 28일에서 12월 5일로 변경합니다."));
  const link = el("a", "공지 화면 원본 열기 ↗");
  link.href = "../schedule-prompt-result/visits/02-notice.png";
  link.target = "_blank";
  link.rel = "noopener";
  area.append(link);
  choose("11월 납품 일정 변경", area);
}

function repaintChat() {
  const log = get("stream");
  const entries = room().turns.map(turn => {
    const item = el("article", "", "turn " + turn.role);
    item.append(el("span", turn.role === "user" ? "나" : "pooka", turn.role === "user" ? "sr" : "author"));
    item.append(el("p", turn.text, turn.source ? "answer" : ""));
    const buttons = el("div", "", "turn-actions");
    if (turn.source) {
      item.append(el("p", "11월 정기 납품 1건이 대상이에요. 기존 납품일은 11월 28일이었어요."));
      buttons.append(action("근거 보기", showSource), action("이 작업 예약", () => {
        submitText("이 작업을 예약해줘", sample);
      }));
    }
    if (turn.action === "document") buttons.append(action("문서 보기", () => ZeroChoices.documents(ui)));
    if (turn.action === "external") buttons.append(action("실행기 선택", () => ZeroChoices.external(ui, turn.request)));
    if (turn.resultId) {
      item.dataset.resultId = turn.resultId;
      buttons.append(action("방문 화면 보기", () => ZeroSchedule.openResult(ui, turn.resultId)));
    }
    if (buttons.hasChildNodes()) item.append(buttons);
    return item;
  });
  if (!entries.length) entries.push(el("p", "새 대화", "empty-thread"));
  log.replaceChildren(...entries);
  get("resume-proposal").hidden = !room().proposal;
  get("message").value = room().draft;
}
function paintPage(view) {
  get("room-name").textContent = room().name;
  get("chat-pane").hidden = view !== "chat";
  get("schedule-pane").hidden = view !== "schedule";
  for (const id of ["chat","schedule"]) {
    if (id === view) get(id + "-link").setAttribute("aria-current", "page");
    else get(id + "-link").removeAttribute("aria-current");
  }
  document.title = room().name + " · " + (view === "chat" ? "채팅" : "스케줄") + " · pooka";
}
function move(view) {
  if (location.hash.slice(1) !== view) history.pushState(null, "", "#" + view);
  closeChoice();
  paintPage(view);
  if (view === "chat") {
    repaintChat();
    get("stream").scrollTop = get("stream").scrollHeight;
  } else ZeroSchedule.open(ui);
}
const ui = {
  get room() { return room(); },
  save, choose,
  chat: () => move("chat"),
  schedule: () => move("schedule"),
  display(title, node) {
    closeChoice();
    paintPage("schedule");
    get("schedule-heading").textContent = title;
    get("schedule-content").replaceChildren(node);
    get("schedule-heading").focus({ preventScroll: true });
  },
  say(text, meta = {}) {
    room().turns.push({ role: "assistant", text, ...meta });
    save();
    if (!get("chat-pane").hidden) {
      repaintChat();
      get("stream").scrollTop = get("stream").scrollHeight;
    }
  },
  result(id) {
    move("chat");
    const result = [...get("stream").querySelectorAll("[data-result-id]")].find(entry => entry.dataset.resultId === id);
    if (result) {
      result.scrollIntoView({ block: "nearest" });
      result.querySelector("button")?.focus({ preventScroll: true });
    }
    ZeroSchedule.openResult(ui, id);
  },
};
function submitText(text, work) {
  text = text.trim();
  if (!text) return;
  const r = room();
  r.turns.push({ role: "user", text });
  if (work) r.lastWork = work;
  if (!work) r.draft = "";
  save();
  repaintChat();
  get("stream").scrollTop = get("stream").scrollHeight;
  if (ZeroSchedule.handle(ui, text)) {
    get("resume-proposal").hidden = !r.proposal;
    return;
  }
  r.lastWork = text;
  save();
  if (ZeroChoices.handle(ui, text)) return;
  if (text === sample) return ui.say(first.turns[1].text, { source: true });
  ui.say("이 요청을 실행할 에이전트를 선택할 수 있어요.", { action: "external", request: text });
}

function openPicker() {
  const choices = el("div", "", "pick-list");
  choices.append(action("문서 선택", () => ZeroChoices.documents(ui), "pick-row"),
    action("실행기 선택", () => {
      const text = room().draft.trim() || room().lastWork;
      if (text) ZeroChoices.external(ui, text);
      else {
        closeChoice();
        ui.say("실행기에 보낼 내용을 입력해 주세요.");
        get("message").focus();
      }
    }, "pick-row"));
  choose("이번 작업에 사용", choices);
}
function switchRoom(id) {
  state.active = id;
  save();
  move("chat");
  get("room-switch").focus();
}
get("room-switch").addEventListener("click", () => {
  const choices = el("div", "", "pick-list");
  for (const [id, r] of Object.entries(state.rooms)) {
    const btn = action(r.name, () => switchRoom(id), "pick-row");
    if (id === state.active) btn.setAttribute("aria-current", "true");
    choices.append(btn);
  }
  choices.append(action("새 채팅방", () => {
    const id = crypto.randomUUID();
    state.rooms[id] = newRoom("새 대화 " + (Object.keys(state.rooms).length - 1));
    switchRoom(id);
  }, "pick-row"));
  choose("채팅방 선택", choices);
});
get("pick").addEventListener("click", openPicker);
get("resume-proposal").addEventListener("click", () => ZeroSchedule.showProposal(ui));
get("message").addEventListener("input", event => { room().draft = event.target.value; save(); });
get("message").addEventListener("keydown", event => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing && event.keyCode !== 229) {
    event.preventDefault(); get("composer").requestSubmit();
  }
});
get("composer").addEventListener("submit", event => { event.preventDefault(); submitText(get("message").value); });
document.querySelector(".skip").addEventListener("click", event => { event.preventDefault(); get("workspace").focus(); });
for (const view of ["chat","schedule"]) {
  get(view + "-link").addEventListener("click", event => { event.preventDefault(); move(view); });
}
window.addEventListener("hashchange", () => move(location.hash === "#schedule" ? "schedule" : "chat"));
move(location.hash === "#schedule" ? "schedule" : "chat");
