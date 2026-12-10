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
it("hands a saved reply's token usage to the chat with the reply's message id", async () => {
  const usage = {
    engine: "openai",
    model: "gpt-5.6-sol",
    input_tokens: 50,
    output_tokens: 20,
    total_tokens: 70,
    cache_read_tokens: 32,
    cache_write_tokens: 0,
  };
  const run = async (done: object) => {
    const data = new TextEncoder().encode(
      [{ type: "text", text: "가" }, done].map((item) => JSON.stringify(item)).join("\n"),
    );
    const input = new ReadableStream<Uint8Array>({
      start(c) {
        c.enqueue(data);
        c.close();
      },
    });
    const seen: { type: string }[] = [];
    const text = await new Response(cliEventStream(input, "thread", "run", (s) => seen.push(s))).text();
    const start = text
      .trim()
      .split("\n\n")
      .map((s) => JSON.parse(s.slice(6)))
      .find((e) => e.type === "TEXT_MESSAGE_START");
    return { done: seen.at(-1), messageId: start.messageId };
  };
  const saved = await run({ type: "done", text: "", usage });
  expect(saved.done).toEqual({ type: "done", messageId: saved.messageId, usage });
  for (const broken of [{ ...usage, input_tokens: -1 }, { ...usage, output_tokens: "20" }, "70"]) {
    expect((await run({ type: "done", usage: broken })).done).toEqual({ type: "done" });
  }
});
it("passes a page request's actions to the card and refuses one it cannot show", async () => {
  const stream = (request: object) =>
    new ReadableStream<Uint8Array>({
      start(c) {
        c.enqueue(new TextEncoder().encode(JSON.stringify({ type: "page_request", request }) + "\n"));
        c.close();
      },
    });
  const base = { id: "p1", url: "https://example.com/", seconds: 60, browsers: ["ego-lite"] };
  const seen: unknown[] = [];
  const actions = [{ type: "type", selector: "#q", text: "김해온" }, { type: "press", key: "Enter" }];
  await new Response(cliEventStream(stream({ ...base, actions }), "thread", "run", (s) => seen.push(s))).text();
  expect(seen[0]).toEqual({ type: "page_request", request: { ...base, actions } });

  const failed = await new Response(
    cliEventStream(stream({ ...base, actions: [{ type: "eval", script: "x" }] }), "thread", "run"),
  ).text();
  expect(failed).toContain("RUN_ERROR");
});
