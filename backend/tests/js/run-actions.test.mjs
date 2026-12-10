import assert from "node:assert/strict";
import { test } from "node:test";
import { runActions } from "../../app/services/monitoring/inspect-page.mjs";

const site = { host: "example.com", subdomains: true };

function fakePage(urls) {
  const calls = [];
  let current = 0;
  return {
    calls,
    ops: {
      url: async () => urls[Math.min(current, urls.length - 1)],
      click: async (selector, timeout) => { calls.push(["click", selector, timeout]); current += 1; },
      clickText: async (text, timeout) => { calls.push(["clickText", text, timeout]); current += 1; },
      fill: async (selector, text, timeout) => { calls.push(["fill", selector, text, timeout]); current += 1; },
      press: async (key) => { calls.push(["press", key]); current += 1; },
      wait: async (ms) => { calls.push(["wait", ms]); current += 1; },
      settle: async () => {},
    },
  };
}

const later = () => Date.now() + 47000;

test("nothing is typed when the page opened on another host", async () => {
  const page = fakePage(["https://accounts.other.test/login"]);
  const outcome = await runActions(page.ops, {
    site, deadline: later(), actions: [{ type: "type", selector: "#q", text: "real value" }],
  });
  assert.deepEqual(outcome, { done: 0, failed: 0, reason: "moved" });
  assert.deepEqual(page.calls, []);
});

test("a step that leaves the site stops the rest before the next input", async () => {
  const page = fakePage(["https://www.example.com/", "https://evil.test/", "https://evil.test/"]);
  const outcome = await runActions(page.ops, {
    site, deadline: later(),
    actions: [{ type: "click", text: "Next" }, { type: "type", selector: "#q", text: "real" }],
  });
  assert.deepEqual(outcome, { done: 1, failed: 0, reason: "moved" });
  assert.deepEqual(page.calls.map(([kind]) => kind), ["clickText"]);
});

test("subdomains count only when the site allows them", async () => {
  const actions = [{ type: "press", key: "Enter" }];
  const shared = await runActions(fakePage(["https://a.example.com/"]).ops, {
    site: { host: "example.com", subdomains: false }, deadline: later(), actions,
  });
  assert.equal(shared.reason, "moved");
  const owned = await runActions(fakePage(["https://a.example.com/"]).ops, { site, deadline: later(), actions });
  assert.deepEqual(owned, { done: 1 });
});

test("each step gets at most the time left before the read", async () => {
  const page = fakePage(["https://example.com/"]);
  const outcome = await runActions(page.ops, {
    site, deadline: Date.now() + 17000,
    actions: [{ type: "click", selector: "#go" }, { type: "wait", ms: 5000 }],
  });
  assert.equal(outcome.done, 2);
  assert.ok(page.calls[0][2] <= 2000 && page.calls[0][2] > 0);
  assert.ok(page.calls[1][1] <= 2000);
});

test("no step starts once the read's time is reached", async () => {
  const page = fakePage(["https://example.com/"]);
  const outcome = await runActions(page.ops, {
    site, deadline: Date.now() + 14000, actions: [{ type: "press", key: "Tab" }],
  });
  assert.deepEqual(outcome, { done: 0, failed: 0, reason: "timeout" });
  assert.deepEqual(page.calls, []);
});

test("a missing site refuses every step", async () => {
  const page = fakePage(["https://example.com/"]);
  const outcome = await runActions(page.ops, { deadline: later(), actions: [{ type: "press", key: "Tab" }] });
  assert.equal(outcome.reason, "moved");
});
