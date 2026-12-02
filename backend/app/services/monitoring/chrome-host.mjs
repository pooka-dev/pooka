// This process owns one profile and survives an app restart during a manual sign-in.
import { randomBytes, randomInt, randomUUID } from "node:crypto";
import { chmod, mkdtemp, readFile, rename, rm, writeFile } from "node:fs/promises";
import http from "node:http";
import { createRequire } from "node:module";
import path from "node:path";
import { inspectPage, QUIET_PERMISSIONS } from "./inspect-page.mjs";

const [profile, executablePath, version] = process.argv.slice(2);
const require = createRequire(import.meta.url);
let core;
try { core = require("playwright-core"); }
catch { core = require("../../../../frontend/node_modules/playwright-core"); }
const context = await core.chromium.launchPersistentContext(path.join(profile, "browser"), {
  executablePath, headless: false, chromiumSandbox: true, viewport: null,
  acceptDownloads: false, timeout: 12000,
  // This is a persistent human sign-in profile. Keep Chrome's credential store and safeguards.
  ignoreDefaultArgs: [
    "--password-store=basic", "--use-mock-keychain", "--disable-component-update",
    "--disable-ipc-flooding-protection", "--disable-popup-blocking",
    "--unsafely-disable-devtools-self-xss-warnings", "--enable-unsafe-swiftshader",
  ],
});
const secret = randomBytes(32).toString("hex");
const windows = process.platform === "win32";
const privateDir = windows ? null : await mkdtemp("/tmp/pooka-chrome-");
const socket = windows ? "\\\\.\\pipe\\pooka-chrome-" + randomUUID() : path.join(privateDir, "work.sock");
const descriptor = path.join(profile, "channel.json");
const waiting = new Map();
let reading = 0;
// A window the user asked to open stays theirs until Chrome closes.
let userOpened = false;

async function read(page, input) {
  const session = await context.newCDPSession(page);
  const events = [];
  let overflow = false;
  session.on("Network.responseReceived", event => {
    if (events.length < 4096) events.push({ method: "Network.responseReceived", params: event });
    else overflow = true;
  });
  try {
    return await inspectPage({
      async evaluate(fn, arg) {
        // Read in a fresh isolated world so site scripts cannot replace URL or DOM accessors.
        const { frameTree } = await session.send("Page.getFrameTree");
        const { executionContextId } = await session.send("Page.createIsolatedWorld", {
          frameId: frameTree.frame.id, worldName: "pooka-monitor",
        });
        const { result, exceptionDetails } = await session.send("Runtime.callFunctionOn", {
          executionContextId, functionDeclaration: String(fn), arguments: [{ value: arg }],
          returnByValue: true,
        });
        if (exceptionDetails) throw new Error("Could not read page");
        return result.value;
      },
      cdp: (method, params) => session.send(method, params),
      events: () => {
        if (overflow) throw new Error("Too many responses");
        return events.splice(0);
      },
      reload: () => page.reload({ waitUntil: "load", timeout: 12000 }),
      waitForLoadState: () => page.waitForLoadState("load", { timeout: 12000 }),
    }, input);
  } finally { await session.detach().catch(() => {}); }
}

async function capture(input) {
  reading += 1;
  try { return await captureOnce(input); } finally { reading -= 1; }
}

async function captureOnce(input) {
  let page;
  if (input.space != null) {
    const prior = waiting.get(input.run);
    if (!prior || prior.ticket !== input.space || prior.page.isClosed())
      return { status: "CHROME_TAB_CLOSED" };
    waiting.delete(input.run);
    clearTimeout(prior.timer);
    page = prior.page;
  } else {
    page = await context.newPage();
  }
  const deadline = setTimeout(() => { void page.close().catch(() => {}); }, 32000);
  let handedOver = false;
  // Only a fresh read tab gets it, and it is removed before a sign-in hand-over.
  let quiet;
  let quietScript;
  try {
    if (input.space == null) {
      quiet = await context.newCDPSession(page);
      ({ identifier: quietScript } = await quiet.send(
        "Page.addScriptToEvaluateOnNewDocument", { source: QUIET_PERMISSIONS },
      ));
      await page.goto(input.url, { waitUntil: "load", timeout: 15000 });
    } else if (input.mode === "chat" && page.url() !== input.url) {
      // After a sign-in a chat read opens the requested page in the same tab, then closes it.
      await page.goto(input.url, { waitUntil: "load", timeout: 15000 });
    }
    const result = await read(page, input);
    if (result.status === "WAITING_AUTH" || result.status === "WAITING_CAPTCHA") {
      await quiet?.send("Page.removeScriptToEvaluateOnNewDocument", { identifier: quietScript })
        .catch(() => {});
      await page.bringToFront();
      const ticket = randomInt(1, 2 ** 31);
      const timer = setTimeout(() => waiting.delete(input.run), 61 * 60000);
      waiting.set(input.run, { ticket, page, timer });
      handedOver = true;
      return { ...result, space: ticket };
    }
    return result;
  } finally {
    clearTimeout(deadline);
    await quiet?.detach().catch(() => {});
    if (!handedOver) await page.close().catch(() => {});
  }
}

const server = http.createServer(async (req, res) => {
  if (req.method !== "POST" || req.headers.authorization !== "Bearer " + secret) {
    res.writeHead(403).end();
    return;
  }
  try {
    let data = "";
    req.setEncoding("utf8");
    for await (const chunk of req) {
      data += chunk;
      if (data.length > 32768) throw new Error("Invalid request");
    }
    let result;
    // Tabs the user opened (a sign-in, for example) also keep the host running.
    const idle = !userOpened && reading === 0 && waiting.size === 0
      && context.pages().every((page) => page.url() === "about:blank");
    if (req.url === "/ping") result = { ready: true, version, idle };
    else if (req.url === "/retire") {
      // Only an idle host closes; a tab waiting for the user's sign-in keeps the old host.
      result = { retired: idle };
      if (idle) setTimeout(() => { void context.close().catch(() => {}); }, 50);
    }
    else if (req.url === "/open") {
      userOpened = true;
      const page = await context.newPage();
      await page.bringToFront();
      result = { status: "CHROME_OPEN" };
    } else if (req.url === "/capture") result = await capture(JSON.parse(data));
    else throw new Error("Unknown operation");
    res.end(JSON.stringify(result));
  } catch { res.end('{"status":"BROWSER_ERROR"}'); }
});
context.on("close", async () => {
  server.close();
  for (const { timer } of waiting.values()) clearTimeout(timer);
  try {
    const active = JSON.parse(await readFile(descriptor, "utf8"));
    if (active.secret === secret) await rm(descriptor, { force: true });
  } finally {
    if (privateDir) await rm(privateDir, { recursive: true, force: true });
  }
});
await new Promise((resolve, reject) => server.once("error", reject).listen(socket, resolve));
if (!windows) await chmod(socket, 0o600);
const temp = descriptor + "." + randomUUID();
await writeFile(temp, JSON.stringify({ socket, secret }), { mode: 0o600 });
await rename(temp, descriptor);
