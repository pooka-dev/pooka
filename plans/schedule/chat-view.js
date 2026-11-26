"use strict";

function showScheduleChat() {
  model.chat ??= {
    turns: [
      { role: "user", text: examplePrompt, example: true },
      { role: "assistant", text: "한빛테크의 11월 정기 납품일이 11월 28일에서 12월 5일로 바뀌었어요.", example: true },
    ],
    lastWork: examplePrompt,
    proposal: null,
    input: "",
  };
  const chat = model.chat;
  const log = main.querySelector("#turns");
  const proposal = main.querySelector("#chat-proposal");
  const confirmButton = main.querySelector("#confirm-proposal");
  const composer = main.querySelector("#chat-composer");
  const input = main.querySelector("#chat-input");
  const suggestion = main.querySelector("#chat-example");
  input.value = chat.input;

  function reply(text, reservationId) {
    chat.turns.push({ role: "assistant", text, reservationId });
  }

  function paint() {
    log.replaceChildren();
    for (const turn of chat.turns) {
      const message = document.createElement("div");
      message.className = "turn " + turn.role;
      const author = document.createElement("small");
      author.textContent = (turn.role === "user" ? "나" : "pooka") + (turn.example ? " · 예시 대화" : "");
      const body = document.createElement("p");
      body.textContent = turn.text;
      message.append(author, body);
      const reservation = turn.reservationId && model.reservations.find(item => item.id === turn.reservationId);
      if (reservation) {
        const link = document.createElement("a");
        link.href = (reservation.completed ? "#result/" : "#reservation/") + reservation.id;
        link.textContent = reservation.completed ? "결과 보기" : "예약 보기";
        message.append(link);
      }
      log.append(message);
    }
    log.scrollTop = log.scrollHeight;
    const draft = chat.proposal;
    proposal.hidden = !draft;
    if (draft) {
      const frequency = draft.repeat === "daily" ? "매일" : weekdays[Number(draft.repeat)] + "요일마다";
      main.querySelector("#proposal-time").textContent = draft.unsupported ? "다시 선택" :
        [draft.repeat ? frequency : "반복 주기 미정", draft.time || "시각 미정", "(서울)"].join(" ");
      main.querySelector("#proposal-prompt").textContent = draft.prompt || "작업 내용 미정";
      confirmButton.disabled = !draft.repeat || !draft.time || !draft.prompt || Boolean(draft.unsupported);
    }
    suggestion.hidden = chat.turns.length > 2;
    persist();
  }

  function cancel() {
    chat.proposal = null;
    reply("예약 제안을 취소했어요.");
  }

  function confirm() {
    const draft = chat.proposal;
    if (!draft?.repeat || !draft.time || !draft.prompt || draft.unsupported) return;
    const id = storeReservation(draft, draft.id);
    chat.proposal = null;
    chat.lastWork = draft.prompt;
    reply(scheduleLabel(draft) + "로 예약했어요. 다음 실행은 " + nextOccurrence(draft) + "입니다.", id);
  }

  composer.addEventListener("submit", event => {
    event.preventDefault();
    const text = input.value.trim();
    if (!text) return;
    chat.turns.push({ role: "user", text });
    chat.input = input.value = "";
    const draft = chat.proposal;
    const command = text.replace(/[.!。！\s]/g, "");
    if (draft && /^(?:예약(?:제안)?)?(?:취소(?:해줘|할게)?|하지마|하지말아줘)$/.test(command)) {
      cancel();
    } else if (draft && /^(?:예약확정|확정해줘|이대로예약해줘|이대로확정해줘)$/.test(command)) {
      if (confirmButton.disabled) reply("예약 시간과 작업 내용을 먼저 알려주세요.");
      else confirm();
    } else {
      const intent = window.PookaScheduleIntent.interpret(text, chat.lastWork, draft);
      if (intent.kind === "draft") {
        chat.proposal = { ...intent, id: draft?.id ?? crypto.randomUUID() };
        if (intent.unsupported) reply(intent.unsupported);
        else if (!intent.prompt) reply("어떤 작업을 반복할까요?");
        else if (!intent.repeat && !intent.time) reply("언제 반복할까요? 예를 들어 ‘매주 월요일 오전 9시’라고 답해주세요.");
        else if (!intent.repeat) reply("매일인가요, 매주 특정 요일인가요?");
        else if (!intent.time) reply("몇 시에 실행할까요?");
        else reply("시간과 작업 내용을 확인해 주세요. 바꾸고 싶은 부분은 채팅에 이어서 적어주세요.");
      } else if (draft) {
        reply("작성 중인 예약이 있어요. 변경할 내용이나 ‘예약 취소’를 입력해 주세요.");
      } else if (/예약(?:을|은)?\s*(?:하는\s*(?:법|방법)|하려면|할\s*수|어떻게|가능|방법|취소|해제|하지\s*마)/.test(text)) {
        reply("이 채팅에서 ‘이걸 매주 월요일 오전 9시에 예약해줘’처럼 요청할 수 있어요.");
      } else {
        chat.lastWork = text;
        reply(text === examplePrompt ? "한빛테크의 11월 정기 납품일은 12월 5일입니다." :
          "이 방에 요청을 남겼어요. 이 작업을 반복하려면 원하는 시간과 주기를 알려주세요.");
      }
    }
    paint();
    input.focus();
  });
  input.addEventListener("input", () => {
    chat.input = input.value;
    persist();
  });
  input.addEventListener("keydown", event => {
    if (event.key !== "Enter" || event.shiftKey || event.isComposing || event.keyCode === 229) return;
    event.preventDefault();
    composer.requestSubmit();
  });
  suggestion.addEventListener("click", () => {
    chat.input = input.value = "이걸 매주 월요일 오전 9시에 예약해줘";
    persist();
    input.focus();
  });
  confirmButton.addEventListener("click", () => {
    confirm();
    paint();
    input.focus();
  });
  main.querySelector("#cancel-proposal").addEventListener("click", () => {
    cancel();
    paint();
    input.focus();
  });
  paint();
}
