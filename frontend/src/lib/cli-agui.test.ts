import { expect, it } from "vitest";
import { cliEventStream } from "./cli-agui";

async function events(lines: object[]) {
  const data = new TextEncoder().encode(lines.map((line) => JSON.stringify(line)).join("\n"));
  // Every UTF-8 byte, including Korean syllables, may arrive in a different chunk.
  const input = new ReadableStream<Uint8Array>({
    start(c) {
      for (const byte of data) c.enqueue(Uint8Array.of(byte));
      c.close();
    },
  });
  const text = await new Response(cliEventStream(input, "thread", "run")).text();
  return text
    .trim()
    .split("\n\n")
    .map((s) => JSON.parse(s.slice(6)));
}
it("renders the CLI delta once and finishes only on its done event", async () => {
  const items = await events([
    { type: "start" },
    { type: "text", text: "금요일" },
    { type: "done" },
  ]);
  expect(items.map((e) => e.type)).toEqual([
    "RUN_STARTED",
    "TEXT_MESSAGE_START",
    "TEXT_MESSAGE_CONTENT",
    "TEXT_MESSAGE_END",
    "RUN_FINISHED",
  ]);
  expect(items[2].delta).toBe("금요일");
});
it("surfaces truncated output as an error", async () => {
  expect((await events([{ type: "text", text: "partial" }])).at(-1).type).toBe("RUN_ERROR");
});
it("reports the issued run, first text and saving to the chat status", async () => {
  const data = new TextEncoder().encode(
    [
      { type: "start", text: "", run: "r-1", engine: "codex" },
      { type: "text", text: "가" },
      { type: "text", text: "나" },
      { type: "saving", text: "" },
      { type: "done", text: "" },
    ]
      .map((line) => JSON.stringify(line))
      .join("\n"),
  );
  const input = new ReadableStream<Uint8Array>({
    start(c) {
      c.enqueue(data);
      c.close();
    },
  });
  const seen: unknown[] = [];
  await new Response(cliEventStream(input, "thread", "run", (s) => seen.push(s))).text();
  expect(seen).toEqual([
    { type: "start", run: "r-1", engine: "codex" },
    { type: "text" },
    { type: "saving" },
    { type: "done" },
  ]);
});
it("reports a stream that ends without done exactly once as an error", async () => {
  for (const lines of [
    [
      { type: "start", run: "r", engine: "claude" },
      { type: "text", text: "가" },
    ],
    [{ type: "saving" }, { type: "error", text: "저장 실패" }],
  ]) {
    const input = new ReadableStream<Uint8Array>({
      start(c) {
        c.enqueue(new TextEncoder().encode(lines.map((l) => JSON.stringify(l)).join("\n")));
        c.close();
      },
    });
    const seen: { type: string }[] = [];
    await new Response(cliEventStream(input, "thread", "run", (s) => seen.push(s))).text();
    expect(seen.filter((s) => s.type === "error")).toHaveLength(1);
  }
});
