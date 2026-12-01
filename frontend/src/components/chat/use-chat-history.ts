import { useLayoutEffect, useRef, useState } from "react";
import { useConversationStore } from "@/stores";
import type { AttentionItem } from "@/components/workbench/attention";

type ChatLocation =
  | { screen: "chat"; roomId: string | null }
  | { screen: "schedule"; roomId?: string; target?: AttentionItem };

function sameScreen(left: ChatLocation, right: ChatLocation) {
  if (left.screen === "schedule") return right.screen === "schedule";
  return right.screen === "chat" && left.roomId === right.roomId;
}

export function useChatHistory(location: ChatLocation) {
  const navigationVersion = useConversationStore((state) => state.navigationVersion);
  const last = useRef({ location, navigationVersion });
  const restoring = useRef<{ destination: ChatLocation } | null>(null);
  const [history, setHistory] = useState<ChatLocation[]>([]);

  useLayoutEffect(() => () => { restoring.current = null; }, []);

  useLayoutEffect(() => {
    const from = last.current;
    last.current = { location, navigationVersion };
    if (sameScreen(from.location, location)) {
      if (location.screen === "schedule" && from.location.screen === "schedule" &&
        (from.location.roomId !== location.roomId || from.location.target !== location.target)) {
        restoring.current = null;
      }
      return;
    }

    const arrived = restoring.current && sameScreen(restoring.current.destination, location);
    restoring.current = null;
    const record = from.location.screen !== location.screen || from.navigationVersion !== navigationVersion;
    setHistory((entries) => {
      let updated = arrived ? entries.slice(0, -1) : entries;
      if (!arrived && record) updated = [...entries.slice(-49), from.location];
      const end = updated.findLastIndex((entry) => !sameScreen(entry, location)) + 1;
      return end === updated.length ? updated : updated.slice(0, end);
    });
  }, [location, navigationVersion]);

  const previous = history.at(-1);
  async function restorePrevious(open: (entry: ChatLocation, stillCurrent: () => boolean) =>
    Promise<"opened" | "missing" | "cancelled" | "failed">) {
    if (!previous || restoring.current) return;
    const request = { destination: previous };
    restoring.current = request;
    let result;
    try {
      result = await open(previous, () => restoring.current === request);
    } finally {
      if (result !== "opened" && restoring.current === request) {
        restoring.current = null;
        if (result === "missing") setHistory((entries) => entries.filter((entry) => !sameScreen(entry, previous)));
      }
    }
  }

  return { previous, restorePrevious };
}
