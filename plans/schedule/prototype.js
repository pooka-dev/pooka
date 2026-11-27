"use strict";

const examplePrompt = "거래처 공지에서 11월 납품일이 어떻게 바뀌었는지 알려줘.";
const sessionKey = "pooka.schedule-prompt-result.v1";
const main = document.querySelector("#content");
const initialDraft = () => ({ repeat: "daily", time: "09:00", prompt: "" });
let model = { draft: initialDraft(), reservations: [] };
try {
  const saved = JSON.parse(sessionStorage.getItem(sessionKey));
  if (saved?.draft && Array.isArray(saved.reservations)) model = saved;
} catch {
  // Some browsers restrict storage when an HTML file is opened directly.
}

function persist() {
  try { sessionStorage.setItem(sessionKey, JSON.stringify(model)); } catch { /* Keep this tab usable in memory. */ }
}

const weekdays = ["일", "월", "화", "수", "목", "금", "토"];
function scheduleLabel(reservation) {
  const day = reservation.repeat === "daily" ? "매일" : "매주 " + weekdays[Number(reservation.repeat)] + "요일";
  return day + " " + reservation.time;
}

// The walkthrough clock is 2026-11-25 08:30 in Seoul. UTC arithmetic here
// represents Seoul wall-clock fields, so the example also works in other zones.
function nextOccurrence(reservation) {
  const [hours, minutes] = reservation.time.split(":").map(Number);
  const clock = Date.UTC(2026, 10, 25, 8, 30);
  const due = new Date(Date.UTC(2026, 10, 25, hours, minutes));
  while (due.getTime() <= clock || (reservation.repeat !== "daily" && due.getUTCDay() !== Number(reservation.repeat))) {
    due.setUTCDate(due.getUTCDate() + 1);
  }
  return (due.getUTCMonth() + 1) + "월 " + due.getUTCDate() + "일 (" + weekdays[due.getUTCDay()] + ") " + reservation.time;
}

function readDraft(form) {
  return {
    repeat: form.elements.repeat.value,
    time: form.elements.time.value,
    prompt: form.elements.prompt.value,
  };
}

function storeReservation(draft, id = crypto.randomUUID()) {
  if (!model.reservations.some(item => item.id === id)) {
    model.reservations.unshift({ id, repeat: draft.repeat, time: draft.time, prompt: draft.prompt, completed: false });
  }
  return id;
}

function showCreate() {
  const form = main.querySelector("form");
  const example = form.querySelector("#example");
  for (const key of ["repeat", "time", "prompt"]) form.elements[key].value = model.draft[key];
  const saveDraft = () => {
    form.elements.prompt.setCustomValidity("");
    model.draft = readDraft(form);
    example.hidden = Boolean(model.draft.prompt.trim());
    persist();
  };
  example.hidden = Boolean(form.elements.prompt.value.trim());
  form.addEventListener("input", saveDraft);
  form.addEventListener("change", saveDraft);
  example.addEventListener("click", () => {
    form.elements.prompt.value = examplePrompt;
    saveDraft();
    form.elements.prompt.focus();
  });
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const draft = readDraft(form);
    draft.prompt = draft.prompt.trim();
    if (!draft.prompt) {
      form.elements.prompt.setCustomValidity("프롬프트를 입력하세요.");
      form.elements.prompt.reportValidity();
      return;
    }
    const id = storeReservation(draft);
    model.draft = initialDraft();
    persist();
    location.hash = "reservation/" + id;
  });
}

function showList() {
  const list = main.querySelector("#reservations");
  if (model.reservations.length === 0) {
    const empty = document.createElement("p");
    empty.className = "empty";
    empty.textContent = "아직 저장한 예약이 없습니다.";
    list.append(empty);
    return;
  }
  for (const reservation of model.reservations) {
    const card = document.createElement("article");
    card.className = "list-row";
    const info = document.createElement("div");
    const prompt = document.createElement("p");
    prompt.textContent = reservation.prompt;
    const status = document.createElement("small");
    status.textContent = scheduleLabel(reservation) + " · " + (reservation.completed ? "최근 결과 있음" : "첫 실행 전");
    info.append(prompt, status);
    const link = document.createElement("a");
    link.href = (reservation.completed ? "#result/" : "#reservation/") + reservation.id;
    link.textContent = reservation.completed ? "결과 보기" : "예약 보기";
    card.append(info, link);
    list.append(card);
  }
}

function showReservation(reservation) {
  if (model.chat?.turns.some(turn => turn.reservationId === reservation.id)) {
    const back = document.createElement("a");
    back.href = "#chat";
    back.textContent = "채팅으로 돌아가기";
    const nav = main.querySelector("nav");
    nav.className = "view-links";
    nav.append(back);
  }
  main.querySelector("[data-prompt]").textContent = reservation.prompt;
  const time = nextOccurrence(reservation);
  if (reservation.completed) {
    main.querySelector("[data-run]").textContent = time + " 실행 · 예시 결과";
    return;
  }
  main.querySelector("[data-due]").textContent = time;
  main.querySelector("[data-repeat]").textContent = scheduleLabel(reservation) + " · 서울";
  if (reservation.prompt === examplePrompt) {
    main.querySelector("#simulate").hidden = false;
    main.querySelector("#play").addEventListener("click", () => {
      reservation.completed = true;
      persist();
      location.hash = "result/" + reservation.id;
    });
  } else {
    main.querySelector(".hint").textContent = "이 프롬프트를 시안에 저장했습니다. 실제 실행은 앱 연동 후 지원합니다.";
  }
}

function render() {
  const [path, id] = location.hash.slice(1).split("/");
  const reservation = model.reservations.find(item => item.id === id);
  let view;
  if (path === "new" || (!path && !model.reservations.length)) view = "create";
  else if (path === "chat") view = "chat";
  else if ((path === "reservation" || path === "result") && reservation) view = reservation.completed ? "result" : "wait";
  else view = "list";
  main.replaceChildren(document.getElementById(view + "-view").content.cloneNode(true));
  if (view === "create") showCreate();
  else if (view === "chat") showScheduleChat();
  else if (view === "list") showList();
  else showReservation(reservation);
  const heading = main.querySelector("h1");
  document.title = heading.textContent + " · pooka";
  heading.focus({ preventScroll: true });
  window.scrollTo(0, 0);
}

window.addEventListener("hashchange", render);
render();
