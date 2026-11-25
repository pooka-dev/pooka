import { setTimeout as delay } from "node:timers/promises";

import { EventType, PROTOCOL_VERSION, type AGUIEvent } from "@ag-ui/client";

export const runtime = "nodejs";

const eventInterval = 185;
const machineIdPattern = /^[a-zA-Z0-9._:-]{1,128}$/;

function isMachineId(value: unknown): value is string {
  return typeof value === "string" && machineIdPattern.test(value);
}

function mockEvents(threadId: string, runId: string, supplierRoom: boolean): AGUIEvent[] {
  const messageId = crypto.randomUUID();
  const stepName = "문서 변경안 준비";
  const text = supplierRoom
    ? [
        "예시 거래처 공지를 기존 현황표와 대조했어요. ",
        "확인이 필요한 내용을 Excel 변경안으로 정리했습니다. ",
        "셀별 변경 내용과 출처를 검토할 수 있어요.",
      ]
    : ["테스트 답변을 보내고 있어요. ", "이 채팅에서 메시지와 실행 상태를 확인할 수 있어요."];

  const events: AGUIEvent[] = [
    { type: EventType.RUN_STARTED, threadId, runId, protocolVersion: PROTOCOL_VERSION },
  ];
  if (supplierRoom) events.push({ type: EventType.STEP_STARTED, stepName });

  events.push({ type: EventType.TEXT_MESSAGE_START, messageId, role: "assistant" });
  for (const delta of text) {
    events.push({ type: EventType.TEXT_MESSAGE_CONTENT, messageId, delta });
  }
  events.push({ type: EventType.TEXT_MESSAGE_END, messageId });

  if (supplierRoom) {
    const toolCallId = crypto.randomUUID();
    const draft = JSON.stringify({ draftId: "supplier-update" });
    events.push(
      {
        type: EventType.TOOL_CALL_START,
        toolCallId,
        toolCallName: "propose_document_changes",
        parentMessageId: messageId,
      },
      { type: EventType.TOOL_CALL_ARGS, toolCallId, delta: draft },
      { type: EventType.TOOL_CALL_END, toolCallId },
      {
        type: EventType.TOOL_CALL_RESULT,
        toolCallId,
        messageId: crypto.randomUUID(),
        content: draft,
        role: "tool",
      },
      { type: EventType.STEP_FINISHED, stepName },
    );
  }

  events.push({ type: EventType.RUN_FINISHED, threadId, runId });
  return events;
}

export async function POST(request: Request): Promise<Response> {
  const input: unknown = await request.json().catch(() => null);
  if (
    !input ||
    typeof input !== "object" ||
    !("threadId" in input) ||
    !("runId" in input) ||
    !isMachineId(input.threadId) ||
    !isMachineId(input.runId)
  ) {
    return Response.json({ error: "Valid threadId and runId are required." }, { status: 400 });
  }

  const events = mockEvents(
    input.threadId,
    input.runId,
    request.headers.get("x-prototype-room") === "suppliers",
  );
  const encoder = new TextEncoder();
  const canceled = new AbortController();
  const signal = AbortSignal.any([request.signal, canceled.signal]);
  let eventIndex = 0;

  const stream = new ReadableStream<Uint8Array>({
    async pull(controller) {
      try {
        if (eventIndex > 0) await delay(eventInterval, undefined, { signal });
        signal.throwIfAborted();

        const event = events[eventIndex];
        if (event) {
          controller.enqueue(encoder.encode(`data: ${JSON.stringify(event)}\n\n`));
          eventIndex += 1;
        }
        if (eventIndex === events.length) controller.close();
      } catch (error) {
        if (!signal.aborted) controller.error(error);
        else if (!canceled.signal.aborted) controller.close();
      }
    },
    cancel() {
      canceled.abort();
    },
  });

  return new Response(stream, {
    headers: {
      "Content-Type": "text/event-stream; charset=utf-8",
      "Cache-Control": "no-cache, no-transform",
      "X-Accel-Buffering": "no",
    },
  });
}
