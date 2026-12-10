import { EventType, PROTOCOL_VERSION, type AGUIEvent } from "@ag-ui/client";
import { parseTokenUsage, type TokenUsage } from "@/api/token-usage";

export type CliQuestionData = {
  id: string;
  items: { prompt: string; choices: string[] }[];
};

export type PageBrowser = "ego-lite" | "chrome";
/** A step the runner asks to do before the page is read; typed and clicked text holds real values. */
export type PageAction =
  | { type: "click"; selector: string }
  | { type: "click"; text: string }
  | { type: "type"; selector: string; text: string }
  | { type: "press"; key: string }
  | { type: "wait"; ms: number };
export type CliPageRequestData = {
  id: string;
  url: string;
  seconds: number;
  browser?: PageBrowser;
  browsers?: PageBrowser[];
  actions?: PageAction[];
};
const isPageBrowser = (value: unknown): value is PageBrowser => value === "ego-lite" || value === "chrome";
const isText = (value: unknown): value is string => typeof value === "string" && value.length > 0;

function pageAction(value: unknown): PageAction | null {
  if (typeof value !== "object" || value === null) return null;
  const step = value as Record<string, unknown>;
  if (step.type === "click" && isText(step.selector)) return { type: "click", selector: step.selector };
  if (step.type === "click" && isText(step.text)) return { type: "click", text: step.text };
  if (step.type === "type" && isText(step.selector) && isText(step.text)) {
    return { type: "type", selector: step.selector, text: step.text };
  }
  if (step.type === "press" && isText(step.key)) return { type: "press", key: step.key };
  if (step.type === "wait" && typeof step.ms === "number") return { type: "wait", ms: step.ms };
  return null;
}

export type CliPageReadData = {
  id: string;
  url: string;
  status: "reading" | "read" | "login" | "error" | "refused";
  chars?: number;
  truncated?: boolean;
  preview?: string;
  message?: string;
  /** The runner's tool call waits while the user signs in to this page in `browser`. */
  waiting?: boolean;
  seconds?: number;
  browser?: PageBrowser;
  need?: "login" | "captcha";
  /** How many of the approved actions ran before the read. */
  actions?: { done: number; total: number };
};

const PAGE_STATUSES = new Set(["reading", "read", "login", "error", "refused"]);

class ReportedFailure extends Error {}

export type CliStatus =
  | {
      type: "start";
      run: string | null;
      engine: string | null;
      followup?: boolean;
      preparedInput?: string;
      inputDisplayLimited?: boolean;
    }
  | { type: "text" }
  | { type: "question"; question: CliQuestionData }
  | { type: "question_cancelled"; id: string }
  | { type: "page_request"; request: CliPageRequestData }
  | { type: "page_request_closed"; id: string }
  | { type: "page_read"; page: CliPageReadData }
  | { type: "saving" }
  /** `usage` comes with API key runner replies whose provider reported token counts. */
  | { type: "done"; messageId?: string; usage?: TokenUsage }
  | { type: "error"; text: string; deliveryUnknown: boolean };

export function cliEventStream(
  body: ReadableStream<Uint8Array>,
  threadId: string,
  runId: string,
  onStatus?: (status: CliStatus) => void,
) {
  const reader = body.getReader();
  const decoder = new TextDecoder();
  const encoder = new TextEncoder();
  const messageId = crypto.randomUUID();
  let pending = "";
  let finished = false;
  let started = false;
  return new ReadableStream<Uint8Array>({
    start(controller) {
      const emit = (event: AGUIEvent) =>
        controller.enqueue(encoder.encode("data: " + JSON.stringify(event) + "\n\n"));
      emit({ type: EventType.RUN_STARTED, threadId, runId, protocolVersion: PROTOCOL_VERSION });
      const consume = (line: string) => {
        if (!line.trim() || finished) return;
        const item = JSON.parse(line);
        if (item.type === "start") {
          onStatus?.({
            type: "start",
            run: typeof item.run === "string" ? item.run : null,
            engine: typeof item.engine === "string" ? item.engine : null,
            ...(item.followup === "queued" ? { followup: true } : {}),
            ...(typeof item.prepared_input === "string" ? { preparedInput: item.prepared_input } : {}),
            ...(item.input_display_limited === true ? { inputDisplayLimited: true } : {}),
          });
          return;
        }
        if (item.type === "question") {
          const question = item.question;
          if (
            typeof question?.id !== "string" ||
            !Array.isArray(question.items) ||
            !question.items.length ||
            !question.items.every(
              (row: { prompt?: unknown; choices?: unknown }) =>
                typeof row.prompt === "string" &&
                Array.isArray(row.choices) &&
                row.choices.every((choice: unknown) => typeof choice === "string"),
            )
          ) {
            throw new Error("실행기의 질문을 확인하지 못했습니다.");
          }
          onStatus?.({ type: "question", question });
          return;
        }
        if (item.type === "question_cancelled" && typeof item.id === "string") {
          onStatus?.({ type: "question_cancelled", id: item.id });
          return;
        }
        if (item.type === "page_request") {
          const request = item.request;
          if (typeof request?.id !== "string" || typeof request.url !== "string" || typeof request.seconds !== "number") {
            throw new Error("페이지 읽기 요청을 확인하지 못했습니다.");
          }
          const browsers = Array.isArray(request.browsers) ? request.browsers.filter(isPageBrowser) : [];
          const actions = Array.isArray(request.actions) ? request.actions.map(pageAction) : [];
          // The user approves exactly these steps; one the card cannot show is not approvable.
          if (actions.some((step: PageAction | null) => step === null)) {
            throw new Error("페이지 읽기 요청을 확인하지 못했습니다.");
          }
          onStatus?.({
            type: "page_request",
            request: {
              id: request.id,
              url: request.url,
              seconds: request.seconds,
              ...(isPageBrowser(request.browser) ? { browser: request.browser } : {}),
              browsers,
              ...(actions.length ? { actions: actions as PageAction[] } : {}),
            },
          });
          return;
        }
        if (item.type === "page_request_closed" && typeof item.id === "string") {
          onStatus?.({ type: "page_request_closed", id: item.id });
          return;
        }
        if (item.type === "page_read") {
          const page = item.page;
          if (typeof page?.id !== "string" || typeof page.url !== "string" || !PAGE_STATUSES.has(page.status)) {
            throw new Error("페이지 읽기 결과를 확인하지 못했습니다.");
          }
          onStatus?.({
            type: "page_read",
            page: {
              id: page.id,
              url: page.url,
              status: page.status,
              ...(typeof page.chars === "number" ? { chars: page.chars } : {}),
              ...(page.truncated === true ? { truncated: true } : {}),
              ...(typeof page.preview === "string" ? { preview: page.preview } : {}),
              ...(typeof page.message === "string" ? { message: page.message } : {}),
              ...(page.waiting === true && typeof page.seconds === "number" ? { waiting: true, seconds: page.seconds } : {}),
              ...(isPageBrowser(page.browser) ? { browser: page.browser } : {}),
              ...(page.need === "login" || page.need === "captcha" ? { need: page.need } : {}),
              ...(typeof page.actions?.done === "number" && typeof page.actions?.total === "number"
                ? { actions: { done: page.actions.done, total: page.actions.total } }
                : {}),
            },
          });
          return;
        }
        if (item.type === "saving") {
          onStatus?.({ type: "saving" });
          return;
        }
        if (item.type === "text" && typeof item.text === "string" && item.text.length) {
          if (!started) {
            emit({ type: EventType.TEXT_MESSAGE_START, messageId, role: "assistant" });
            started = true;
            onStatus?.({ type: "text" });
          }
          emit({ type: EventType.TEXT_MESSAGE_CONTENT, messageId, delta: item.text });
        } else if (item.type === "done") {
          if (started) emit({ type: EventType.TEXT_MESSAGE_END, messageId });
          emit({ type: EventType.RUN_FINISHED, threadId, runId });
          finished = true;
          const usage = parseTokenUsage(item.usage);
          onStatus?.(usage && started ? { type: "done", messageId, usage } : { type: "done" });
        } else if (item.type === "error") {
          throw new ReportedFailure(item.text || "CLI 실행이 중단됐습니다.");
        }
      };
      const read = async () => {
        try {
          while (!finished) {
            const part = await reader.read();
            if (part.done) {
              consume(pending + decoder.decode());
              break;
            }
            pending += decoder.decode(part.value, { stream: true });
            let index;
            while ((index = pending.indexOf("\n")) >= 0) {
              consume(pending.slice(0, index));
              pending = pending.slice(index + 1);
            }
            if (pending.length > 1024 * 1024)
              throw new Error("CLI 응답 크기가 한도를 초과했습니다.");
          }
          if (!finished) throw new Error("CLI 완료 상태를 확인할 수 없습니다.");
          controller.close();
        } catch (error) {
          if (!finished) {
            const message = error instanceof Error ? error.message : "CLI 연결 오류";
            onStatus?.({
              type: "error",
              text: message,
              deliveryUnknown: !(error instanceof ReportedFailure),
            });
            emit({ type: EventType.RUN_ERROR, message });
            controller.close();
          }
        } finally {
          await reader.cancel().catch(() => undefined);
        }
      };
      void read();
    },
    cancel() {
      finished = true;
      return reader.cancel();
    },
  });
}
