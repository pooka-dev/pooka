import { describe, expect, it } from "vitest";
import {
  disconnected,
  initialSession,
  parseFeedItem,
  reduceSession,
  sessionEventsUrl,
  type FeedItem,
} from "./cli-session";

const event = (seq: number, text: string, source: "pooka" | "cli" = "cli"): FeedItem => ({
  type: "event",
  seq,
  at: "2026-11-26T05:32:07+00:00",
  source,
  text,
  phase: "running",
});

describe("session feed frames", () => {
  it("accepts only documented shapes and drops raw protocol frames", () => {
    expect(parseFeedItem('{"type":"event","seq":1,"at":"x","source":"cli","text":"a"}')).toBe(null);
    expect(parseFeedItem('{"type":"stream_event","event":{"type":"content_block_delta"}}')).toBe(
      null,
    );
    expect(parseFeedItem('{"type":"gap","from":5,"to":2}')).toBe(null);
    expect(parseFeedItem("not json")).toBe(null);
    expect(
      parseFeedItem(
        '{"type":"event","seq":3,"at":"x","source":"cli","text":"<b>a</b>","phase":"running"}',
      ),
    ).toMatchObject({ type: "event", seq: 3, text: "<b>a</b>" });
  });

  it("ignores duplicates after a reconnect and keeps the order", () => {
    let state = reduceSession(initialSession("Codex"), {
      type: "hello",
      engine: "Codex",
      phase: "running",
      first: 1,
      last: 2,
    });
    for (const item of [event(1, "a"), event(2, "b"), event(2, "b"), event(1, "a"), event(3, "c")])
      state = reduceSession(state, item);
    expect(state.rows.map((row) => (row.kind === "event" ? row.text : "gap"))).toEqual([
      "a",
      "b",
      "c",
    ]);
    expect(state.last).toBe(3);
  });

  it("tells a truncated first view from output missed while reconnecting", () => {
    const first = reduceSession(initialSession("Claude Code"), { type: "gap", from: 1, to: 40 });
    expect(first.recentOnly).toBe(true);
    expect(first.missed).toBe(false);
    const later = reduceSession(reduceSession(first, event(41, "x")), {
      type: "gap",
      from: 42,
      to: 50,
    });
    expect(later.missed).toBe(true);
    expect(later.rows.at(-1)).toMatchObject({ kind: "gap", initial: false, from: 42, to: 50 });
  });

  it("keeps the last confirmed output when the viewer disconnects or loses access", () => {
    const live = reduceSession(initialSession("Codex"), event(1, "a"));
    expect(disconnected(live).observer).toBe("disconnected");
    expect(disconnected(live).rows).toHaveLength(1);
    const revoked = reduceSession(live, { type: "end", phase: "failed", reason: "revoked" });
    expect(revoked.observer).toBe("revoked");
    expect(revoked.phase).toBe("running");
    expect(disconnected(revoked).observer).toBe("revoked");
  });

  it("treats an expired viewer as a lost connection, not lost access", () => {
    const live = reduceSession(initialSession("Codex"), event(1, "a"));
    const expired = reduceSession(live, { type: "end", phase: "running", reason: "expired" });
    expect(expired.observer).toBe("disconnected");
  });

  it("builds the proxied read-only events URL", () => {
    expect(sessionEventsUrl("r", "u", 7.9)).toBe(
      "/api/workbench/runtime/rooms/r/cli-runs/u/events?after=7",
    );
  });
});
