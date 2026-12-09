import { describe, expect, it } from "vitest";
import { conversationMessageToChatMessage, type RawMessage } from "./conversation-to-chat";

function makeMessage(modelName: string | null): RawMessage {
  return {
    id: "msg-1",
    conversation_id: "room-1",
    role: "assistant",
    content: "예약 결과 본문",
    created_at: "2026-12-09T00:00:00Z",
    model_name: modelName,
  };
}

describe("conversationMessageToChatMessage", () => {
  it("marks both local-schedule and local-monitor assistant posts with local-schedule origin", () => {
    expect(conversationMessageToChatMessage(makeMessage("local-schedule")).origin).toBe(
      "local-schedule",
    );
    expect(conversationMessageToChatMessage(makeMessage("local-monitor")).origin).toBe(
      "local-schedule",
    );
  });

  it("leaves ordinary assistant messages without local-schedule origin", () => {
    expect(conversationMessageToChatMessage(makeMessage("claude-sonnet-4-5")).origin).toBeUndefined();
    expect(conversationMessageToChatMessage(makeMessage(null)).origin).toBeUndefined();
  });
});
