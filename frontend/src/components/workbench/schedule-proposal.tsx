"use client";

import { MonitorBrowserSelect, type MonitorBrowser } from "./monitor-browser";
import { useAuthStore } from "@/stores";
import { CaptchaPolicy } from "./captcha-policy";
import { useWorkspaceText } from "@/lib/workspace-copy";
import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { apiClient } from "@/lib/api-client";
import { emptyNoticeScope, NoticeUpload, NoticeScopeFields, NoticeScopeSummary } from "./notice-scope";
import { formatRunTime } from "./monitor-status";
import type {
  PromptEngine,
  ScheduleDraftContextRead,
  ScheduleTaskKind,
} from "@/lib/schedule/contract";
import {
  Notice,
  checkboxClass,
  disclosureClass,
  fieldClass,
  hintClass,
  roomPath,
  sectionClass,
  selectClass,
  useWorkbenchData,
} from "./shared";

type Recurrence = {
  interval_minutes: number;
  timezone: string;
  at_time: string | null;
  weekday: number | null;
};
type Source = { id: string; filename: string; format: "text" | "workbook" };
type Proposal = { notice_pins?:Record<string,string>; id: string; deadline: string; next_due: string };
type Intent = {
  status: "ordinary" | "needs_time" | "proposal" | "unsupported_once";
  recurrence: Recurrence | null;
};

const labels: Record<ScheduleTaskKind, string> = {
  prompt: "AI 프롬프트 실행",
  web: "웹 페이지 확인",
  reminder: "고정 알림",
  checklist: "체크리스트",
  review: "방 자료 검토",
  summary: "방 자료 요약",
  modify: "XLSX 변경 초안",
};
const promptEngineFallbacks: Record<PromptEngine, { label: string; destination: string | null }> = {
  claude: { label: "Claude Code", destination: "Claude Code (Anthropic)" },
  codex: { label: "Codex CLI", destination: "Codex (OpenAI)" },
  agy: { label: "Antigravity CLI", destination: "Antigravity CLI (Google)" },
  local: { label: "로컬 모델", destination: null },
};
const webCue = /페이지|사이트|포털|거래처\s*(?:공지|알림)/u;
const workbookCue = /셀|시트|장부|엑셀|xlsx|단가표/iu;
const roomMaterialCue = /첨부|자료|체크리스트|문서/u;
const days = ["월", "화", "수", "목", "금", "토", "일"];
const zone = () => Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
const reservation =
  /(?:예약(?:을)?\s*(?:(?:등록|설정)\s*)?(?:해\s*(?:줘|주세요|줄래요)|등록|설정)|(?:예약|스케줄)(?:을|로)?\s*(?:잡아|걸어)\s*(?:줘|주세요|줄래요))[.!?。]*$/u;
const abbreviatedReservation =
  /예약(?:을)?\s*(?:(?:등록|설정)\s*)?(?:해\s*)?(?:줘|주세요|줄래요)?[.!?。]*$/u;
const recurrencePhrase =
  /매일|날마다|매주|요일마다|분마다|분\s*간격으로|격주|평일|주말|매월|매달|매년/u;
const knownCommand =
  /(?:알려|올려|확인해|실행해|점검해|보내|정리해|찾아|걸어|요약해|검토해|수정해|고쳐|바꿔|업데이트해|써|작성해|분석해|번역해|만들어|추천해)\s*(?:줘|주세요|줄래요)[.!?。]*$/u;

const directEnding = /[가-힣]\s*(?:줘|주세요|줄래요)[.!?。]*$/u;
const directCommandEnding = /(?:줘|주세요|줄래요)[.!?。]*$/u;
const scheduleQuestion =
  /(?:알림|알람|예약|스케줄).{0,24}(?:하는|하는지|되는)\s*(?:법|방법)|(?:알림|알람)(?:을|를|은)?\s*(?:취소|해제|삭제|조회|중지)/u;
const taskDescription = /^[가-힣]+(?:는|던|하는지|되는지)(?=\s|$)/u;
const onceModifier = /(?:^|\s)(?:딱\s*)?한\s*번(?:만)?(?=\s|$)/u;
const alarmObject = /(?:알림|알람)(?:을|를)?\s*[가-힣]+\s*(?:줘|주세요|줄래요)[.!?。]*$/u;
const notRequest =
  /(?:(?:예약|스케줄|알림|알람|등록|설정|반복|자동|실행)(?:을|를|은|는|으로)?\s*(?:하지\s*(?:마|말|않)|안\s*해|취소|해제|삭제|조회|중지|꺼|끄)|(?:알림|알람|예약|스케줄).{0,24}(?:하는|하는지|되는)\s*(?:법|방법)|예약(?:된|\s*(?:방법|가능)|할\s*수))/u;
const checklistPost =
  /체크리스트(?:를)?\s*(?:(?:이\s*방|여기)(?:에|로)\s*)?올려\s*(?:줘|주세요|줄래요)[.!?。]*$/u;
const clockPrefix =
  /^(?:(?:아침|저녁|오전|오후)\s*)?(?:\d{1,2}|열한|열두|한|두|세|네|다섯|여섯|일곱|여덟|아홉|열)\s*(?:시(?:\s*(?:반|\d{1,2}\s*분))?|:\s*\d{2})(?:에)?(?=$|\s|[,.;!?])/u;
const reminderCommand =
  /^(?:(?:알림|알람)(?:을|를)?\s*)?(?:알려|보내|예약해|등록해|설정해|걸어)\s*(?:줘|주세요|줄래요)[.!?。]*$/u;
const alarmDelivery =
  /(?:알림|알람)(?:을|를)?\s*(?:울려|알려|보내|걸어)\s*(?:줘|주세요|줄래요)[.!?。]*$/u;
const eventReminder =
  /^.{0,80}(?:시작|종료|마감)(?:을|를)?\s*알려\s*(?:줘|주세요|줄래요)[.!?。]*$/u;
const alarmReservation =
  /(?:알림|알람)(?:을|를)?\s*(?:예약(?:을)?\s*(?:등록|설정)?|등록|설정)(?:해\s*)?(?:줘|주세요|줄래요)?[.!?。]*$/u;
const quotedRecord = /^(?:예시|예문|기록|이전 요청|과거 요청|대화 기록)\s*:/u;
const recurringPrefix =
  /^(?:(?:이걸|이것을)\s+)?(?:매일|날마다|매주\s*[월화수목금토일]요일(?:마다)?|[월화수목금토일]요일마다|(?:매\s*)?\d+\s*분(?:마다|\s*간격으로))(?:에|,)?\s+/u;

function isDatedReminder(row: string): boolean {
  const day = /^(?:오늘|내일|모레)\s+/u.exec(row);
  if (!day) return false;
  const rest = row.slice(day[0].length);
  const normalized = rest.replace(onceModifier, " ").trim();
  const clock = clockPrefix.exec(normalized);
  if (!clock) return false;
  const task = normalized.slice(clock[0].length).replace(/^[,.;!?\s]+/u, "").trim();
  // An explicit once-only or alarm instruction gets a local decision even for a new verb.
  return (
    (directCommandEnding.test(task) && onceModifier.test(rest)) ||
    alarmObject.test(task) ||
    alarmDelivery.test(task) ||
    alarmReservation.test(task) ||
    reminderCommand.test(task) ||
    eventReminder.test(task)
  );
}

function isRecurringRequest(row: string): boolean {
  const cadence = recurringPrefix.exec(row);
  if (cadence) {
    const task = row.slice(cadence[0].length).replace(clockPrefix, "").replace(/^,\s*/u, "").trim();
    if (!task) return false;
    return (
      !taskDescription.test(task) &&
      (directEnding.test(task) || abbreviatedReservation.test(task) || alarmReservation.test(task))
    );
  }
  // Handle abbreviated cadence and timing that follows the subject.
  return (
    recurrencePhrase.test(row) &&
    (knownCommand.test(row) ||
      checklistPost.test(row) ||
      alarmDelivery.test(row) ||
      alarmReservation.test(row) ||
      abbreviatedReservation.test(row))
  );
}

const referentialPrefix = /^(?:이걸|이것을|방금\s*(?:요청|한\s*거|작업|내용)|위\s*(?:작업|요청|내용)|직전\s*(?:요청|작업))(?:\s|$)/u;

function isRecurringReminder(row: string): boolean {
  if (referentialPrefix.test(row) && !/알림|알람/u.test(row)) return false;
  const cadence = recurringPrefix.exec(row);
  if (!cadence) return false;
  const task = row.slice(cadence[0].length).replace(clockPrefix, "").trim();
  const roomPost =
    /(?:이\s*방|여기)(?:에|로)/u.test(task) &&
    /공지|안내|메시지|메모|알림/u.test(task) &&
    /(?:올려|게시해|남겨)\s*(?:줘|주세요|줄래요)[.!?。]*$/u.test(task);
  if (/^(?:예약|등록|설정)해\s*(?:줘|주세요|줄래요)[.!?。]*$/u.test(task)) return false;
  return (
    roomPost || reminderCommand.test(task) || alarmDelivery.test(task) || eventReminder.test(task)
  );
}

function stripFencedBlocks(text: string): string {
  const lines = text.split(/\r\n|[\n\r\u2028\u2029]/u);
  let openLen = 0;
  return lines
    .map((line) => {
      if (openLen === 0) {
        const open = /^[ \t]*(`{3,})[^`]*$/u.exec(line);
        if (open) {
          openLen = open[1]!.length;
          return " ";
        }
        return line;
      }
      const close = /^[ \t]*(`{3,})[ \t]*$/u.exec(line);
      if (close && close[1]!.length >= openLen) openLen = 0;
      return " ";
    })
    .join("\n");
}

export function isScheduleComposerCandidate(text: string): boolean {
  if (Array.from(text.trim()).length > 32000) return false;
  const plain = stripFencedBlocks(text.normalize("NFKC")).replace(
    /"[^"]*"|'[^']*'|`[^`]*`|“[^”]*”|‘[^’]*’/gu,
    " ",
  );
  const rows = plain
    .split(/\r\n|[\n\r\u2028\u2029]/u)
    .map((part) => part.trim())
    .filter((row) => !!row && !row.startsWith(">") && !quotedRecord.test(row));
  if (!rows.length || rows.some((row) => notRequest.test(row))) return false;
  return rows.some(
    (row) =>
      (!row.endsWith("?") || row.endsWith("줄래요?")) &&
      !scheduleQuestion.test(row) &&
      (reservation.test(row) || isDatedReminder(row) || isRecurringRequest(row)),
  );
}

function taskKind(text: string): ScheduleTaskKind {
  if (/https?:\/\//u.test(text)) return "web";
  if (checklistPost.test(text.trim())) return "checklist";
  const request = text.normalize("NFKC").trim();
  if (alarmReservation.test(request) || isRecurringReminder(request)) return "reminder";
  if ((workbookCue.test(text) && /수정|고쳐|바꿔/u.test(text)) || /셀\s+.+바꿔/u.test(text))
    return "modify";
  if (roomMaterialCue.test(text) && /요약/u.test(text)) return "summary";
  if (roomMaterialCue.test(text) && /검토/u.test(text)) return "review";
  if (/체크리스트(?:를)?\s*예약/u.test(text)) return "checklist";
  if (webCue.test(text)) return "web";
  return "prompt";
}

interface DraftProps {
  room: string;
  text?: string;
  recurrence?: Recurrence;
  attachmentIds?: string[];
  onSendAsOrdinary?: () => void;
  onDone: () => void;
  onCancel: () => void;
}

export function ScheduleDraft({
  room,
  text = "",
  recurrence,
  attachmentIds,
  onSendAsOrdinary,
  onDone,
  onCancel,
}: DraftProps) {
  const ui = useWorkspaceText();
  const path = "/workbench/" + roomPath(room) + "/monitors";
  const formId = useId();
  const cache = useQueryClient();
  const [kind, setKind] = useState<ScheduleTaskKind>(() => taskKind(text));
  const [name, setName] = useState("");
  const [instruction, setInstruction] = useState(text);
  const [promptEdited, setPromptEdited] = useState(false);
  const instructionEdited = useRef(false);
  const runnerTouched = useRef(false);
  const sourcesTouched = useRef(false);
  const [draftContext, setDraftContext] = useState<ScheduleDraftContextRead>();
  const [contextLoading, setContextLoading] = useState(false);
  const [contextError, setContextError] = useState<unknown>();
  const [contextAttempt, setContextAttempt] = useState(0);
  const attachmentKey = (attachmentIds ?? []).slice(0, 5).join(",");
  const [promptEngine, setPromptEngine] = useState<PromptEngine>("claude");
  const [promptModel, setPromptModel] = useState("");
  const [promptEffort, setPromptEffort] = useState("");
  const [allowExternalPrompt, setAllowExternalPrompt] = useState(false);
  const [selectedFileIds, setSelectedFileIds] = useState<string[]>([]);
  const [selectedWebRuleIds, setSelectedWebRuleIds] = useState<string[]>([]);
  const [itemText, setItemText] = useState("");
  const items = itemText
    .split(/\r?\n/u)
    .map((line) => line.trim())
    .filter(Boolean);
  const preferred = useAuthStore(state => state.user?.monitor_browser ?? "ego-lite");
  const [browser, setBrowser] = useState<MonitorBrowser>(preferred);
  const [skipCaptcha, setSkipCaptcha] = useState(false);
  const [keepScreenshots, setKeepScreenshots] = useState(true);
  const [url, setUrl] = useState(() => text.match(/https?:\/\/[^\s]+/u)?.[0] ?? "");
  const [period, setPeriod] = useState(
    recurrence ? (recurrence.at_time ? "clock" : "interval") : "",
  );
  const [minutes, setMinutes] = useState(recurrence?.interval_minutes ?? 60);
  const [time, setTime] = useState(recurrence?.at_time ?? "");
  const [day, setDay] = useState(recurrence?.weekday?.toString() ?? "");
  const [source, setSource] = useState("");
  const [book, setBook] = useState("");
  const [selection, setSelection] = useState("fixed");
  const [scope, setScope] = useState(emptyNoticeScope);
  const effective = kind === "modify" && selection === "notice";
  const [sheet, setSheet] = useState("");
  const [cell, setCell] = useState("");
  const [valueType, setValueType] = useState("text");
  const [value, setValue] = useState("");
  const [proposal, setProposal] = useState<Proposal>();
  const sectionRef = useRef<HTMLElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const dismissRef = useRef<() => void>(() => {});
  useEffect(() => {
    heading.current?.focus();
  }, [proposal?.id]);
  useEffect(() => {
    const node = sectionRef.current;
    if (!node) return;
    const onKeyDown = (event: KeyboardEvent) => {
      if (
        event.key !== "Escape" ||
        event.defaultPrevented ||
        event.isComposing ||
        event.keyCode === 229
      )
        return;
      const targetEl = event.target instanceof Element ? event.target : null;
      if (targetEl?.closest("select,dialog,[role='dialog']")) return;
      event.preventDefault();
      dismissRef.current();
    };
    node.addEventListener("keydown", onKeyDown);
    return () => node.removeEventListener("keydown", onKeyDown);
  }, []);
  useEffect(() => {
    if (kind !== "prompt") return;
    const controller = new AbortController();
    let active = true;
    setContextLoading(true);
    setContextError(undefined);
    const ids = attachmentKey ? attachmentKey.split(",") : [];
    void apiClient
      .post<ScheduleDraftContextRead>(
        path + "/schedule-draft-context",
        {
          text: text.trim(),
          attachment_ids: ids,
        },
        { signal: controller.signal },
      )
      .then((ctx) => {
        if (!active || !ctx) return;
        setDraftContext(ctx);
        if (text.trim() && !instructionEdited.current && ctx.suggested_prompt) {
          setInstruction(ctx.suggested_prompt);
        }
        if (!sourcesTouched.current) {
          const preselected = (ctx.sources ?? [])
            .filter((item) => item.kind === "file" && item.preselected)
            .slice(0, 5)
            .map((item) => item.id);
          if (preselected.length) setSelectedFileIds(preselected);
        }
        if (!runnerTouched.current) {
          const nextEngine = ctx.default_engine ?? "claude";
          const runner = (ctx.runners ?? []).find((item) => item.engine === nextEngine);
          const nextModel = ctx.default_model ?? runner?.model ?? runner?.models[0]?.id ?? "";
          const modelObj =
            runner?.models.find((item) => item.id === nextModel) ?? runner?.models[0];
          const nextEffort =
            nextEngine === "local"
              ? ""
              : (ctx.default_effort ??
                  runner?.default_effort ??
                  modelObj?.default_effort ??
                  modelObj?.efforts[0] ??
                  "");
          setPromptEngine(nextEngine);
          setPromptModel(nextModel);
          setPromptEffort(nextEffort);
          setAllowExternalPrompt(false);
        }
      })
      .catch((reason) => {
        if (active && !controller.signal.aborted) setContextError(reason);
      })
      .finally(() => {
        if (active) setContextLoading(false);
      });
    return () => {
      active = false;
      controller.abort();
    };
  }, [kind, path, text, attachmentKey, contextAttempt]);
  const [error, setError] = useState<unknown>();
  const requiresFreshPreview = error instanceof Error && "status" in error && error.status === 409;
  const lock = useRef(false);
  const [busy, setBusy] = useState(false);
  const needsSource = ["review", "summary", "modify"].includes(kind);
  const extractive = kind === "review" || kind === "summary";
  const extraction =
    kind === "summary"
      ? ui("선택한 자료의 처음 3줄을 요약으로 게시합니다.")
      : ui("선택한 자료의 처음 6줄을 검토용으로 게시합니다.");
  const choices = useWorkbenchData<Source[]>(
    roomPath(room) + "/monitors/task-sources",
    false,
    needsSource,
  );
  const timezone = recurrence?.timezone ?? zone();
  const promptRunners = draftContext?.runners ?? [];
  const selectedRunner = promptRunners.find((item) => item.engine === promptEngine);
  const promptExternal = promptEngine !== "local";
  const promptDestination =
    selectedRunner?.destination ?? promptEngineFallbacks[promptEngine].destination;
  const promptModels = selectedRunner?.models ?? [];
  const selectedPromptModel =
    promptModels.find((item) => item.id === promptModel) ?? promptModels[0];
  const promptEfforts = promptEngine === "local" ? [] : (selectedPromptModel?.efforts ?? []);
  const effectivePromptModel = promptModels.length
    ? (selectedPromptModel?.id ?? "")
    : promptModel;
  const effectivePromptEffort =
    promptEngine === "local"
      ? ""
      : promptEfforts.length
        ? (promptEfforts.includes(promptEffort)
            ? promptEffort
            : (selectedPromptModel?.default_effort ?? promptEfforts[0] ?? ""))
        : promptEffort;

  function handlePromptEngineChange(next: PromptEngine) {
    runnerTouched.current = true;
    setPromptEngine(next);
    setAllowExternalPrompt(false);
    const runner = promptRunners.find((item) => item.engine === next);
    const nextModel = runner?.model ?? runner?.models[0]?.id ?? "";
    const modelObj = runner?.models.find((item) => item.id === nextModel) ?? runner?.models[0];
    setPromptModel(nextModel);
    setPromptEffort(
      next === "local"
        ? ""
        : (runner?.default_effort ?? modelObj?.default_effort ?? modelObj?.efforts[0] ?? ""),
    );
  }

  function handlePromptModelChange(nextModel: string) {
    runnerTouched.current = true;
    setPromptModel(nextModel);
    const modelObj = promptModels.find((item) => item.id === nextModel);
    if (modelObj && (!promptEffort || !modelObj.efforts.includes(promptEffort))) {
      setPromptEffort(modelObj.default_effort ?? modelObj.efforts[0] ?? "");
    }
  }

  function toggleSourceFile(id: string) {
    sourcesTouched.current = true;
    setSelectedFileIds((prev) =>
      prev.includes(id)
        ? prev.filter((item) => item !== id)
        : prev.length < 5
          ? [...prev, id]
          : prev,
    );
  }

  function toggleWebRule(id: string) {
    sourcesTouched.current = true;
    setSelectedWebRuleIds((prev) =>
      prev.includes(id)
        ? prev.filter((item) => item !== id)
        : prev.length < 3
          ? [...prev, id]
          : prev,
    );
  }

  async function act(operation: () => Promise<void>) {
    if (lock.current) return;
    lock.current = true;
    setBusy(true);
    setError(undefined);
    try {
      await operation();
    } catch (error) {
      setError(error);
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }

  function preview(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void act(async () => {
      let parsed: string | number | boolean | null = value;
      if (kind === "checklist") {
        if (!items.length || items.length > 20)
          throw new Error("체크리스트 항목을 1개부터 20개까지 입력하세요.");
        if (items.some((item) => Array.from(item).length > 160))
          throw new Error("각 체크리스트 항목을 160자 이내로 입력하세요.");
      }
      if (kind === "modify" && !effective && valueType === "number") {
        parsed = Number(value);
        if (!value.trim() || !Number.isFinite(parsed)) throw new Error("유효한 숫자를 입력하세요.");
      } else if (valueType === "boolean") {
        parsed = value === "true";
      } else if (valueType === "empty") {
        parsed = null;
      }
      if (kind === "prompt" && promptExternal && !allowExternalPrompt) {
        throw new Error("외부 실행기 전송 동의를 확인하세요.");
      }
      if (kind === "prompt") {
        setProposal(
          await apiClient.post<Proposal>(path + "/proposals", {
            name: name.trim(),
            url: "",
            prompt_engine: promptEngine,
            prompt_model: effectivePromptModel || null,
            prompt_effort: promptEngine === "local" ? null : effectivePromptEffort || null,
            allow_external: promptExternal && allowExternalPrompt,
            external_consent_destination:
              promptExternal && allowExternalPrompt ? promptDestination : null,
            interval_minutes: period === "interval" ? minutes : 1440,
            timezone,
            at_time: period === "clock" ? time : null,
            weekday: period === "clock" && day ? Number(day) : null,
            task: {
              kind: "prompt",
              instruction: instruction.trim(),
              ...(selectedFileIds.length ? { source_file_ids: selectedFileIds } : {}),
              ...(selectedWebRuleIds.length ? { monitor_rule_ids: selectedWebRuleIds } : {}),
            },
          }),
        );
        return;
      }
      setProposal(
        await apiClient.post<Proposal>(path + "/proposals", {
          name: name.trim(),
          ...(kind === "web" && {
            browser,
            skip_captcha: skipCaptcha,
            keep_screenshots: keepScreenshots,
          }),
          url: kind === "web" ? url.trim() : "",
          interval_minutes: period === "interval" ? minutes : 1440,
          timezone,
          at_time: period === "clock" ? time : null,
          weekday: period === "clock" && day ? Number(day) : null,
          task: {
            kind,
            instruction: kind === "checklist" ? name.trim() : instruction.trim(),
            ...(kind === "checklist" && { items }),
            ...(effective && {notice_scope:scope}),
            source_id: needsSource && !effective ? source : null,
            operation: extractive ? "leading_lines" : null,
            change:
              kind === "modify" && !effective
                ? { workbook_id: book, sheet, cell: cell.trim().toUpperCase(), value: parsed }
                : null,
          },
        }),
      );
    });
  }

  async function dismissDraft(edit: boolean) {
    await act(async () => {
      if (proposal) await apiClient.delete(path + "/proposals/" + proposal.id);
      if (edit) setProposal(undefined);
      else onCancel();
    });
  }
  dismissRef.current = () => {
    if (!busy) void dismissDraft(false);
  };

  return (
    <section
      ref={sectionRef}
      data-unsaved-draft="true"
      className={sectionClass}
      aria-label={ui("예약 제안")}
    >
      <h3 ref={heading} tabIndex={-1} className="text-body font-semibold">
        {proposal ? ui("예약 내용 확인") : ui("새 예약 제안")}
      </h3>
      {proposal ? (
        <>
          <p className="text-body break-words">
            {name} · {ui(labels[kind])}
          </p>
          <p className="text-meta text-muted-foreground">
            {period === "interval"
              ? ui("{0}분마다", [minutes])
              : `${day ? ui("매주 {0}요일", [ui(days[Number(day)]!)]) : ui("매일")} ${time}`}{" "}
            · {timezone}
          </p>
          {proposal.next_due && (
            <p className="text-body">{ui("다음 실행 예상")}{" "}
              <time dateTime={proposal.next_due}>{formatRunTime(proposal.next_due, timezone, ui.locale)}</time>
            </p>
          )}
          {effective && proposal.notice_pins && <details><summary>{ui("검토한 공지의 SHA-256")}</summary>{Object.entries(proposal.notice_pins).map(([id,hash])=><p key={id} className="wrap-anywhere">{choices.data?.find(f=>f.id===id)?.filename??id} · {hash}</p>)}</details>}
          {effective && <NoticeScopeSummary scope={scope} files={choices.data ?? []} timezone={timezone}/>}
          {kind === "checklist" ? (
            <ul aria-label={ui("게시할 체크리스트")} className="text-body list-disc space-y-1 pl-5">
              {items.map((item, index) => (
                <li className="wrap-anywhere" key={index}>
                  {item}
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-body break-words whitespace-pre-wrap">{instruction}</p>
          )}
          {extractive && <p className="text-body">{extraction} {ui("결과는 이 방에 남습니다.")}</p>}
          {kind === "prompt" && (
            <>
              <p className={hintClass}>
                {ui(selectedRunner?.label ?? promptEngineFallbacks[promptEngine].label)}
                {effectivePromptModel ? ` · ${effectivePromptModel}` : ""}
                {promptEngine !== "local" && effectivePromptEffort ? ` · ${effectivePromptEffort}` : ""}
                {" · "}
                {promptExternal
                  ? ui("규칙 시간대의 오늘, 가명처리한 프롬프트를 {0}으로 전송합니다.", [
                      promptDestination ?? "",
                    ])
                  : ui("로컬 모델 · 기기 내 처리")}
              </p>
              {(selectedFileIds.length > 0 || selectedWebRuleIds.length > 0) && (
                <p className={hintClass}>
                  {ui("첨부 자료")}{" "}
                  {[
                    ...selectedFileIds.map(
                      (id) => draftContext?.sources.find((s) => s.id === id)?.label ?? id,
                    ),
                    ...selectedWebRuleIds.map(
                      (id) => draftContext?.sources.find((s) => s.id === id)?.label ?? id,
                    ),
                  ].join(", ")}
                </p>
              )}
              <p className={hintClass}>
                {ui("결과는 이 방의 예약 결과로만 남으며 CLI 대화 이력에 섞이지 않습니다.")}
              </p>
            </>
          )}
          {kind === "web" && <p className={hintClass}>{browser === "chrome" ? "Chrome" : "ego lite"} · {url} · {ui(skipCaptcha ? "CAPTCHA가 나타나면 이번 회차를 건너뜁니다." : "CAPTCHA가 나타나면 직접 풀 때까지 기다립니다.")}</p>}
          {kind === "web" && <p className={hintClass}>{ui("포털 접근과 로그인은 실행 시 확인합니다. 기본 비교는 기기에서 처리합니다.")}</p>}
          {needsSource && !effective && (
            <p className={hintClass}>
              {choices.data?.find((file) => file.id === source)?.filename}
            </p>
          )}
          {kind === "modify" && !effective && (
            <p className={hintClass}>
              {choices.data?.find((file) => file.id === book)?.filename} · {sheet}!
              {cell.toUpperCase()} · {valueType === "empty" ? ui("빈 셀") : value}
            </p>
          )}
          <div className="flex flex-wrap gap-2">
            <Button
              type="button"
              size="decision"
              disabled={busy || requiresFreshPreview}
              onClick={() =>
                void act(async () => {
                  await apiClient.post(path + "/proposals/" + proposal.id + "/confirm");
                  await cache.invalidateQueries({ queryKey: ["workbench"] });
                  onDone();
                })
              }
            >{ui("예약 확정")}
            </Button>
            <Button
              type="button"
              variant="outline"
              disabled={busy}
              onClick={() => void dismissDraft(true)}
            >{ui("다시 편집")}
            </Button>
            <Button
              type="button"
              variant="ghost"
              disabled={busy}
              onClick={() => void dismissDraft(false)}
            >{ui("취소")}
            </Button>
          </div>
        </>
      ) : (
        <form className="space-y-3" onSubmit={preview} inert={busy} aria-busy={busy}>
          <label className={fieldClass} htmlFor={formId + "-name"}>{ui("예약 이름")}
            <Input
              id={formId + "-name"}
              value={name}
              required
              maxLength={120}
              onChange={(event) => setName(event.target.value)}
            />
          </label>
          <label className={fieldClass}>{ui("업무")}
            <select
              className={selectClass}
              value={kind}
              onChange={(event) => setKind(event.target.value as ScheduleTaskKind)}
            >
              {Object.entries(labels).map(([key, label]) => (
                <option key={key} value={key}>
                  {ui(label)}
                </option>
              ))}
            </select>
          </label>
          {kind === "checklist" ? (
            <div className="space-y-1">
              <label className={fieldClass} htmlFor={formId + "-items"}>{ui("체크리스트 항목")}
              </label>
              <Textarea
                id={formId + "-items"}
                aria-describedby={formId + "-items-hint"}
                value={itemText}
                rows={4}
                required
                onChange={(event) => setItemText(event.target.value)}
              />
              <p id={formId + "-items-hint"} className={hintClass}>{ui("한 줄에 한 항목씩 입력하세요. 최대 20개, 항목당 160자까지 입력할 수 있습니다.")}
              </p>
            </div>
          ) : (
            <div className="space-y-1">
              <label className={fieldClass} htmlFor={formId + "-instruction"}>
                {kind === "prompt"
                  ? ui("실행할 프롬프트")
                  : kind === "reminder"
                    ? ui("알림 내용")
                    : ui("예약 메모")}
                <Textarea
                  id={formId + "-instruction"}
                  value={instruction}
                  rows={kind === "prompt" ? 4 : 3}
                  required
                  maxLength={kind === "prompt" ? 8000 : 2048}
                  onChange={(event) => {
                    instructionEdited.current = true;
                    setPromptEdited(true);
                    setInstruction(event.target.value);
                  }}
                />
              </label>
              {kind === "prompt" && draftContext?.prompt_from_previous_turn && !promptEdited && (
                <p role="status" className={hintClass}>
                  {ui("직전 채팅 요청에서 가져왔습니다.")}
                </p>
              )}
            </div>
          )}
          {kind === "prompt" && (
            <div className="space-y-3">
              {contextLoading && (
                <p className={hintClass}>{ui("실행기와 방 자료를 확인하는 중…")}</p>
              )}
              <Notice error={contextError} />
              {Boolean(contextError) && (
                <Button
                  type="button"
                  size="sm"
                  variant="outline"
                  onClick={() => setContextAttempt((n) => n + 1)}
                >
                  {ui("다시 시도")}
                </Button>
              )}
              {draftContext?.runner_notice === "API_RUNNER_SCHEDULE_UNSUPPORTED" && (
                <p role="status" className="text-meta text-status-warning">
                  {ui("API 키 실행기는 예약 실행을 지원하지 않아 CLI 또는 로컬 모델로 실행합니다.")}
                </p>
              )}
              <label className={fieldClass} htmlFor={formId + "-prompt-engine"}>
                {ui("프롬프트 실행기")}
                <select
                  id={formId + "-prompt-engine"}
                  className={selectClass}
                  value={promptEngine}
                  onChange={(event) => handlePromptEngineChange(event.target.value as PromptEngine)}
                >
                  {(promptRunners.length
                    ? promptRunners
                    : (["claude", "codex", "agy", "local"] as PromptEngine[]).map((engine) => ({
                        engine,
                        label: promptEngineFallbacks[engine].label,
                        location: engine === "local" ? ("local" as const) : ("external" as const),
                        available: true,
                        detail: "",
                        destination: promptEngineFallbacks[engine].destination,
                        model: null,
                        models: [],
                        default_effort: null,
                      }))
                  ).map((runner) => (
                    <option key={runner.engine} value={runner.engine}>
                      {ui(runner.label)}
                      {runner.location === "local" ? ` (${ui("기기 내")})` : ""}
                      {!runner.available ? ` · ${ui("연결 필요")}` : ""}
                    </option>
                  ))}
                </select>
              </label>
              {selectedRunner && !selectedRunner.available && (
                <p className="text-meta text-status-warning">{ui(selectedRunner.detail)}</p>
              )}
              {promptModels.length > 0 && (
                <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,9rem),1fr))] gap-2">
                  <label className={fieldClass} htmlFor={formId + "-prompt-model"}>
                    {ui("모델")}
                    <select
                      id={formId + "-prompt-model"}
                      className={selectClass}
                      value={effectivePromptModel}
                      onChange={(event) => handlePromptModelChange(event.target.value)}
                    >
                      {promptModels.map((item) => (
                        <option key={item.id} value={item.id}>
                          {item.label}
                        </option>
                      ))}
                    </select>
                  </label>
                  {promptEfforts.length > 0 && (
                    <label className={fieldClass} htmlFor={formId + "-prompt-effort"}>
                      {ui("노력 수준")}
                      <select
                        id={formId + "-prompt-effort"}
                        className={selectClass}
                        value={effectivePromptEffort}
                        onChange={(event) => {
                          runnerTouched.current = true;
                          setPromptEffort(event.target.value);
                        }}
                      >
                        {promptEfforts.map((level) => (
                          <option key={level} value={level}>
                            {level}
                          </option>
                        ))}
                      </select>
                    </label>
                  )}
                </div>
              )}
              {(draftContext?.sources?.length ?? 0) > 0 && (
                <details
                  open={selectedFileIds.length > 0 || selectedWebRuleIds.length > 0}
                  className="rounded-md border p-2"
                >
                  <summary className={disclosureClass}>
                    {ui("함께 참고할 이 방의 자료")} ({selectedFileIds.length + selectedWebRuleIds.length})
                  </summary>
                  <div className="mt-2 space-y-2">
                    {(draftContext?.sources ?? []).map((item) => {
                      const checked =
                        item.kind === "file"
                          ? selectedFileIds.includes(item.id)
                          : selectedWebRuleIds.includes(item.id);
                      const unbaselined = item.kind === "web_rule" && item.has_baseline === false;
                      const disabled =
                        (!checked &&
                          (item.kind === "file"
                            ? selectedFileIds.length >= 5
                            : selectedWebRuleIds.length >= 3)) ||
                        (!checked && unbaselined);
                      const checkboxId = `${formId}-src-${item.id}`;
                      return (
                        <label
                          key={item.id}
                          htmlFor={checkboxId}
                          className="text-body flex items-start gap-2"
                        >
                          <input
                            id={checkboxId}
                            type="checkbox"
                            className={checkboxClass}
                            checked={checked}
                            disabled={disabled}
                            onChange={() =>
                              item.kind === "file"
                                ? toggleSourceFile(item.id)
                                : toggleWebRule(item.id)
                            }
                          />
                          <span className="min-w-0 wrap-anywhere">
                            {item.label}
                            {(item.detail || unbaselined) && (
                              <span className="text-meta text-muted-foreground block">
                                {item.kind === "web_rule"
                                  ? [
                                      unbaselined ? ui("첫 수집 전") : ui("최신 저장 스냅샷 재사용"),
                                      item.detail,
                                    ]
                                      .filter(Boolean)
                                      .join(" · ")
                                  : item.detail
                                    ? ui(item.detail)
                                    : null}
                              </span>
                            )}
                          </span>
                        </label>
                      );
                    })}
                  </div>
                </details>
              )}
              {promptExternal ? (
                <div className="space-y-1">
                  <label
                    htmlFor={formId + "-prompt-consent"}
                    className="text-body flex items-start gap-2"
                  >
                    <input
                      id={formId + "-prompt-consent"}
                      type="checkbox"
                      required
                      className={checkboxClass}
                      checked={allowExternalPrompt}
                      onChange={(event) => {
                        runnerTouched.current = true;
                        setAllowExternalPrompt(event.target.checked);
                      }}
                    />
                    {ui(
                      "규칙 시간대의 오늘, 가명처리한 프롬프트와 선택한 자료를 {0}으로 전송하는 데 동의합니다.",
                      [promptDestination ?? ""],
                    )}
                  </label>
                  <p className={hintClass}>
                    {ui(
                      "개인정보는 기기에서 가명처리되며, 검증된 NER 프로필이 없으면 문장형 프롬프트는 외부 전송을 중단합니다. 결과는 이 방의 예약 결과로만 남습니다.",
                    )}
                  </p>
                </div>
              ) : (
                <p className={hintClass}>
                  {ui("로컬 모델은 기기 내에서만 실행되며 외부로 전송되지 않습니다.")}
                </p>
              )}
            </div>
          )}
          {kind === "web" && (
            <label className={fieldClass} htmlFor={formId + "-url"}>{ui("페이지 URL")}
              <Input
                id={formId + "-url"}
                type="url"
                value={url}
                required
                onChange={(event) => setUrl(event.target.value)}
              />
            </label>
          )}
          {kind === "web" && <MonitorBrowserSelect value={browser} onChange={setBrowser} />}
          {kind === "web" && <CaptchaPolicy skip={skipCaptcha} onChange={setSkipCaptcha} />}
          {kind === "web" && (
            <div className="space-y-1">
              <label htmlFor={formId + "-keep-screenshots"} className="text-body flex items-start gap-2">
                <input
                  id={formId + "-keep-screenshots"}
                  type="checkbox"
                  className={checkboxClass}
                  checked={keepScreenshots}
                  onChange={(event) => setKeepScreenshots(event.target.checked)}
                />
                {ui("방문 화면 7일 로컬 보관")}
              </label>
              <p className={hintClass}>
                {ui("허용한 영역만 개인정보를 가려 기기에 7일 보관하며 외부로 보내지 않습니다.")}
              </p>
            </div>
          )}
          {kind === "modify" && <label className={fieldClass}>{ui("값 선택 방식")}
            <select className={selectClass} value={selection} onChange={e=>setSelection(e.target.value)}>
              <option value="fixed">{ui("고정값")}</option><option value="notice">{ui("유효 공지 자동 선택")}</option>
            </select></label>}
          {effective && <NoticeUpload room={room} refresh={choices.refetch}/>}
          {effective && <NoticeScopeFields scope={scope} change={setScope} files={choices.data ?? []}/>}
          {extractive && <p className={hintClass}>{extraction} {ui("결과는 이 방에 남습니다.")}</p>}
          {needsSource && !effective && (
            <label className={fieldClass}>{ui("자료")}
              <select
                value={source}
                required
                className={selectClass}
                onChange={(event) => setSource(event.target.value)}
              >
                <option value="">{ui("첨부 자료를 선택하세요")}</option>
                {choices.data
                  ?.filter((file) => file.format === "text")
                  .map((file) => (
                    <option key={file.id} value={file.id}>
                      {file.filename}
                    </option>
                  ))}
              </select>
            </label>
          )}
          {kind === "modify" && !effective && (
            <fieldset className="space-y-2 rounded-md border p-3">
              <legend className="text-body px-1">{ui("수정할 기존 문서")}</legend>
              <label className={fieldClass}>{ui("대상 XLSX")}
                <select
                  value={book}
                  required
                  className={selectClass}
                  onChange={(event) => setBook(event.target.value)}
                >
                  <option value="">{ui("XLSX 선택")}</option>
                  {choices.data
                    ?.filter((file) => file.format === "workbook")
                    .map((file) => (
                      <option key={file.id} value={file.id}>
                        {file.filename}
                      </option>
                    ))}
                </select>
              </label>
              <div className="grid grid-cols-2 gap-2">
                <label className={fieldClass} htmlFor={formId + "-sheet"}>{ui("시트")}
                  <Input
                    id={formId + "-sheet"}
                    value={sheet}
                    maxLength={31}
                    required
                    onChange={(event) => setSheet(event.target.value)}
                  />
                </label>
                <label className={fieldClass} htmlFor={formId + "-cell"}>{ui("셀")}
                  <Input
                    id={formId + "-cell"}
                    value={cell}
                    placeholder="A1"
                    required
                    pattern="[A-Za-z]{1,3}[1-9][0-9]{0,6}"
                    onChange={(event) => setCell(event.target.value)}
                  />
                </label>
              </div>
              <label className={fieldClass}>{ui("값 종류")}
                <select
                  value={valueType}
                  className={selectClass}
                  onChange={(event) => {
                    setValueType(event.target.value);
                    setValue(event.target.value === "boolean" ? "true" : "");
                  }}
                >
                  <option value="text">{ui("텍스트")}</option>
                  <option value="number">{ui("숫자")}</option>
                  <option value="boolean">{ui("참·거짓")}</option>
                  <option value="empty">{ui("빈 셀")}</option>
                </select>
              </label>
              {valueType === "boolean" ? (
                <label className={fieldClass}>{ui("새 값")}
                  <select
                    value={value}
                    className={selectClass}
                    onChange={(event) => setValue(event.target.value)}
                  >
                    <option value="true">{ui("참")}</option>
                    <option value="false">{ui("거짓")}</option>
                  </select>
                </label>
              ) : (
                valueType !== "empty" && (
                  <label className={fieldClass} htmlFor={formId + "-value"}>{ui("새 값")}
                    <Input
                      id={formId + "-value"}
                      value={value}
                      required
                      onChange={(event) => setValue(event.target.value)}
                    />
                  </label>
                )
              )}
              <p className={hintClass}>{ui("회차마다 초안을 만들고 문서에서 내용을 검토해 확정합니다.")}</p>
            </fieldset>
          )}
          <label className={fieldClass}>{ui("반복 방식")}
            <select
              className={selectClass}
              required
              value={period}
              onChange={(event) => setPeriod(event.target.value)}
            >
              <option value="">{ui("반복 방식 선택")}</option>
              <option value="interval">{ui("분 간격")}</option>
              <option value="clock">{ui("매일 또는 매주")}</option>
            </select>
          </label>
          {period === "interval" && (
            <label className={fieldClass} htmlFor={formId + "-interval"}>{ui("분 간격")}
              <Input
                id={formId + "-interval"}
                type="number"
                value={minutes}
                required
                min={1}
                max={525600}
                onChange={(event) => setMinutes(event.target.valueAsNumber)}
              />
            </label>
          )}
          {period === "clock" && (
            <div className="grid grid-cols-2 gap-2">
              <label className={fieldClass}>{ui("요일")}
                <select
                  className={selectClass}
                  value={day}
                  onChange={(event) => setDay(event.target.value)}
                >
                  <option value="">{ui("매일")}</option>
                  {days.map((label, index) => (
                    <option key={label} value={index}>{ui("매주 {0}요일", [ui(label)])}
                    </option>
                  ))}
                </select>
              </label>
              <label className={fieldClass} htmlFor={formId + "-time"}>{ui("시각")}
                <Input
                  id={formId + "-time"}
                  type="time"
                  value={time}
                  required
                  onChange={(event) => setTime(event.target.value)}
                />
              </label>
            </div>
          )}
          <p className={hintClass}>{timezone}</p>
          <div className="flex flex-wrap gap-2">
            <Button type="submit" size="decision" disabled={busy}>{ui("예약 미리보기")}
            </Button>
            {onSendAsOrdinary && (
              <Button
                type="button"
                variant="outline"
                disabled={busy}
                onClick={() => {
                  onCancel();
                  onSendAsOrdinary();
                }}
              >
                {ui("예약이 아니라 지금 바로 질문 보내기")}
              </Button>
            )}
            <Button
              type="button"
              variant="ghost"
              disabled={busy}
              onClick={() => void dismissDraft(false)}
            >{ui("취소")}
            </Button>
          </div>
          <Notice error={needsSource ? choices.error : undefined} />
        </form>
      )}
      <Notice error={error} />
    </section>
  );
}

export const ordinaryScheduleNotice = "예약 요청으로 해석하지 못했습니다.";

// Bind a local detection result to this input revision, even when the user edits away and back.
export function useScheduleFallback(text: string) {
  const revision = useRef(0);
  const [fallback, setFallback] = useState<{ text: string; reason: "detected" | "bypass" }>();
  useEffect(() => {
    setFallback(undefined);
    return () => {
      revision.current += 1;
    };
  }, [text]);
  const active = fallback?.text === text ? fallback : undefined;
  return {
    ordinary: Boolean(active),
    detectedOrdinary: active?.reason === "detected",
    userBypass: active?.reason === "bypass",
    onOrdinary() {
      const submitted = revision.current;
      return () => {
        if (revision.current === submitted) setFallback({ text, reason: "detected" });
      };
    },
    bypass(value: string) {
      setFallback({ text: value, reason: "bypass" });
    },
  };
}

export function useScheduleComposer() {
  const ui = useWorkspaceText();
  const [draft, setDraft] = useState<{
    room: string;
    text: string;
    recurrence?: Recurrence;
    attachmentIds?: string[];
    onSendAsOrdinary?: () => void;
    version: number;
    clearConfirmedInput: () => void;
  }>();
  const [failure, setFailure] = useState<unknown>();
  const [notice, setNotice] = useState("");
  const draftVersion = useRef(0);
  useEffect(
    () => () => {
      draftVersion.current += 1;
    },
    [],
  );
  return {
    async intercept(
      text: string,
      ensureRoom: () => Promise<string>,
      clearConfirmedInput: () => void,
      options?: {
        attachmentIds?: string[];
        onSendAsOrdinary?: () => void;
      },
    ): Promise<boolean> {
      if (!isScheduleComposerCandidate(text)) return false;
      if (draft) {
        setNotice("열려 있는 예약 제안을 먼저 확정하거나 취소하세요.");
        return true;
      }
      const version = ++draftVersion.current;
      setFailure(undefined);
      setNotice("");
      try {
        const room = await ensureRoom();
        const reply = await apiClient.post<Intent>(
          "/workbench/" + roomPath(room) + "/monitors/schedule-detection",
          { text: text.trim(), timezone: zone() },
        );
        if (reply.status === "ordinary") return false;
        if (reply.status === "unsupported_once") {
          if (version === draftVersion.current)
            setNotice("현재는 반복 예약만 등록할 수 있습니다. 일회성 예약은 등록되지 않았습니다.");
          return true;
        }
        if (version === draftVersion.current)
          setDraft({
            room,
            text,
            recurrence: reply.recurrence ?? undefined,
            attachmentIds: options?.attachmentIds,
            onSendAsOrdinary: options?.onSendAsOrdinary,
            version,
            clearConfirmedInput,
          });
      } catch (error) {
        if (version === draftVersion.current) setFailure(error);
      }
      return true;
    },
    card: (
      <>
        {draft && (
          <div className="max-h-[50dvh] overflow-y-auto overscroll-contain p-1">
            <ScheduleDraft
              key={draft.version}
              room={draft.room}
              text={draft.text}
              recurrence={draft.recurrence}
              attachmentIds={draft.attachmentIds}
              onSendAsOrdinary={draft.onSendAsOrdinary}
              onCancel={() => {
                setDraft(undefined);
                document.getElementById("cli-message-input")?.focus({ preventScroll: true });
              }}
              onDone={() => {
                if (draft.version !== draftVersion.current) return;
                draft.clearConfirmedInput();
                setDraft(undefined);
                setNotice("POOKA에 예약을 등록했습니다.");
              }}
            />
          </div>
        )}
        <Notice error={failure} />
        {notice && (
          <p role="status" className={hintClass}>
            {ui(notice)}
          </p>
        )}
      </>
    ),
  };
}
