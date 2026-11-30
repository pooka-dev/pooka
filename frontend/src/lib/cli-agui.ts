import { EventType, PROTOCOL_VERSION, type AGUIEvent } from "@ag-ui/client";

export type CliQuestionData = {
  id: string;
  items: { prompt: string; choices: string[] }[];
};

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
  | { type: "saving" }
  | { type: "done" }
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
          onStatus?.({ type: "done" });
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
