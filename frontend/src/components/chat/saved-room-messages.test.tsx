import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { PropsWithChildren } from "react";
import { afterEach, expect, it, vi } from "vitest";
import { apiClient } from "@/lib/api-client";
import type { ConversationMessage } from "@/types";
import { useSavedRoomMessages } from "./saved-room-messages";

afterEach(() => vi.restoreAllMocks());

function message(
  id: string,
  room: string,
  time: number,
  model = "local-schedule",
): ConversationMessage {
  return {
    id,
    conversation_id: room,
    role: "assistant",
    content: id,
    model_name: model,
    created_at: new Date(time * 1000).toISOString(),
  };
}

it("merges scheduled posts into the visible room once, preserves older posts and scopes room switches", async () => {
  const client = new QueryClient();
  const saved = message("saved", "alpha", 4);
  let recent = [
    saved,
    message("first", "alpha", 2),
    message("private", "beta", 3),
    message("runner", "alpha", 1, "cli"),
  ];
  const get = vi
    .spyOn(apiClient, "get")
    .mockImplementation(async (path: string) =>
      path.includes("/alpha/") ? recent : [message("other", "beta", 5)],
    );
  const history = [message("chat", "alpha", 7, "cli"), saved, message("old-room", "beta", 6)];
  const view = renderHook(
    ({ room }: { room: string | null }) => useSavedRoomMessages(room, history),
    {
      initialProps: { room: null as string | null },
      wrapper: ({ children }: PropsWithChildren) => (
        <QueryClientProvider client={client}>{children}</QueryClientProvider>
      ),
    },
  );
  expect(get).not.toHaveBeenCalled();
  view.rerender({ room: "alpha" });
  const ids = () => view.result.current.map((m) => m.id);
  await waitFor(() => expect(ids()).toEqual(["first", "saved", "chat"]));
  recent = [message("second", "alpha", 8)];
  await act(async () => {
    await client.invalidateQueries();
  });
  await waitFor(() => expect(ids()).toEqual(["first", "saved", "chat", "second"]));
  view.rerender({ room: "beta" });
  expect(ids()).toEqual(["old-room"]);
  await waitFor(() => expect(ids()).toEqual(["other", "old-room"]));
  view.rerender({ room: null });
  expect(ids()).toEqual([]);
});
