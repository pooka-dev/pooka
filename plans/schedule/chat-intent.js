// Offline interaction fixture. A recognized request produces an editable proposal.
window.PookaScheduleIntent = (() => {
  const weekdays = "일월화수목금토";
  const cadence = /(?:매일|날마다|매주\s*([일월화수목금토])요일(?:마다)?|([일월화수목금토])요일마다|매주)(?:에|로)?/;
  const spokenHours = ["", "한", "두", "세", "네", "다섯", "여섯", "일곱", "여덟", "아홉", "열", "열한", "열두"];
  const clock = /(?<![가-힣\d])(오전|오후|아침|저녁)?\s*(\d{1,2}|한|두|세|네|다섯|여섯|일곱|여덟|아홉|열한|열두|열)\s*(?::\s*(\d{2})(?!\d)|시(?:\s*(반|\d{1,2}\s*분))?)(?:마다|으로|로|에)?/;
  const command = /(?:예약(?:을|으로)?\s*(?:설정|등록|추가|부탁|걸어)?\s*(?:해\s*(?:줘|주세요|줄래요?|주실래요?)|해요|합니다|하세요|줘|주세요)?)[.!?。\s]*$/;
  const referent = /^(?:(?:이걸|이거|그걸|그거|이대로|그대로)|(?:(?:이|그|위|앞의|직전|방금|같은|방금\s*요청한)\s*)+(?:내용|작업|요청|질문|메시지|프롬프트)(?:을|를|으로)?)[\s,.!]*$/;
  const adjustment = /(?:바꿔\s*(?:줘|주세요)|(?:변경|수정)\s*해\s*(?:줘|주세요)|해\s*(?:줘|주세요))[.!\s]*$/;
  const unsupportedCadence = /평일(?:마다)?|주말(?:마다)?|격주|매달|매월|매년|하루\s*걸러|한\s*번만|한\s*번(?=\s*예약)|\d+\s*(?:분|시간|일|주)\s*(?:마다|간격)|(?:오늘|내일|모레|\d{1,2}월\s*\d{1,2}일|\d{4}-\d{2}-\d{2})(?:에|(?=\s*(?:오전|오후|\d{1,2}[:시]|예약)))|(?:다음|이번)\s*주\s*[월화수목금토일]요일|[월화수목금토일](?:요일)?\s*[,·/와과]\s*[월화수목금토일](?:요일)?/g;
  const notARequest = /^(?:취소|그만|아니요)[.!\s]*$|(?:하지\s*(?:마|말|않)|안\s*해|예약(?:을|은)?\s*(?:취소|해제|삭제|조회|중지)|예약된|예약\s*(?:방법|가능)|예약할\s*수|예약하는\s*(?:법|방법))/;

  function parseTime(match) {
    if (!match) return "";
    const [, period, hourText, colonMinute, spokenMinute] = match;
    let hour = /^\d/.test(hourText) ? Number(hourText) : spokenHours.indexOf(hourText);
    const minute = spokenMinute === "반" ? 30 : parseInt(colonMinute || spokenMinute || "0", 10);
    if (hour > 23 || minute > 59 || (period && (hour < 1 || hour > 12))) return "";
    if (period) hour = hour % 12 + (period === "오후" || period === "저녁" ? 12 : 0);
    return String(hour).padStart(2, "0") + ":" + String(minute).padStart(2, "0");
  }

  function interpret(text, previousPrompt = "", draft = null) {
    const input = text.trim();
    const ordinary = { kind: "message" };
    if (!input || notARequest.test(input) || /[?？]$/.test(input) && !/줄래요?[?？]$/.test(input)) return ordinary;
    const editPrompt = draft && input.match(/^(?:프롬프트|작업 내용|요청 내용)(?:를|을|은|는)?\s+([\s\S]+?)(?:으로|로)\s*(?:바꿔|변경해|수정해)\s*(?:줘|주세요)[.!\s]*$/);
    if (editPrompt) return { ...draft, kind: "draft", prompt: editPrompt[1].trim() };
    const frequency = input.match(cadence);
    const chosenDay = draft && input.match(/^([일월화수목금토])요일(?:로|에|이요|요)?(?=\s*(?:$|오전|오후|\d|바꿔|수정|변경|해줘|[.!]))/);
    const time = input.match(clock);
    // A date inside the task («매일 9시에 12월 5일에 납품할 건을 찾아줘») stays in the prompt.
    const schedulePart = frequency && time ? input.slice(0, Math.max(frequency.index + frequency[0].length, time.index + time[0].length)) : input;
    const unsupported = schedulePart.match(unsupportedCadence);
    const scheduling = input.match(command);
    const action = /(?:줘|주세요|줄래요?|해요|해라|하세요|해|하기)[.!?。\s]*$/.test(input);
    if (!draft && !scheduling && !((frequency || unsupported) && action)) return ordinary;
    if (draft && !scheduling && !frequency && !chosenDay && !time && !unsupported && draft.prompt) return ordinary;

    let prompt = input;
    if (unsupported) prompt = schedulePart.replace(unsupportedCadence, "") + input.slice(schedulePart.length);
    prompt = prompt.replace(command, "").replace(cadence, "").replace(clock, "").trim().replace(/^[,，]\s*|\s*[,，]$/g, "");
    if (chosenDay) prompt = prompt.replace(chosenDay[0], "").trim();
    const subject = prompt.replace(adjustment, "").trim();
    const scheduleAnswer = draft && /^(?:(?:시간|시각|주기|요일|예약)(?:을|는|은|만)?)?(?:요|이요|예요|이에요|입니다|야)?[.!\s]*$/.test(subject);
    if (!prompt || scheduleAnswer || referent.test(prompt) || adjustment.test(prompt) && (!subject || referent.test(subject))) {
      prompt = draft?.prompt || previousPrompt || "";
    }
    let repeat = draft?.repeat || "";
    if (chosenDay) repeat = String(weekdays.indexOf(chosenDay[1]));
    if (frequency) {
      const weekday = frequency[1] || frequency[2];
      repeat = weekday ? String(weekdays.indexOf(weekday)) : /매일|날마다/.test(frequency[0]) ? "daily" : "";
    }
    const result = { kind: "draft", prompt, repeat, time: time ? parseTime(time) : draft?.time || "" };
    if (input.match(new RegExp(clock.source, "g"))?.length > 1) {
      result.time = "";
      result.repeat = "";
      result.unsupported = "예약 하나에 적용할 반복 주기와 시각을 하나씩 알려주세요.";
    } else if (unsupported) {
      result.repeat = "";
      result.unsupported = "매일 또는 매주 한 요일로 실행할지 알려주세요.";
    } else if (draft?.unsupported && !repeat) {
      result.unsupported = draft.unsupported;
    }
    return result;
  }

  return { interpret };
})();
