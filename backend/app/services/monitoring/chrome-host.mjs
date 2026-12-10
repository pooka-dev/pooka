// This process owns one profile. Reads run in headless Chrome; a window opens on the same profile
// only for a sign-in the user must finish, and the process survives an app restart while it waits.
import { randomBytes, randomInt, randomUUID } from "node:crypto";
import { chmod, mkdtemp, readFile, rename, rm, writeFile } from "node:fs/promises";
import http from "node:http";
import { createRequire } from "node:module";
import path from "node:path";
import { setTimeout as delay } from "node:timers/promises";
import { inspectPage, QUIET_PERMISSIONS, runActions } from "./inspect-page.mjs";

const [profile, executablePath, version] = process.argv.slice(2);
const require = createRequire(import.meta.url);
let core;
try { core = require("playwright-core"); }
catch { core = require("../../../../frontend/node_modules/playwright-core"); }
const userData = path.join(profile, "browser");
const LAUNCH = {
  executablePath, chromiumSandbox: true, viewport: null, acceptDownloads: false, timeout: 12000,
  // This is a persistent human sign-in profile. Keep Chrome's credential store and safeguards.
  ignoreDefaultArgs: [
    "--password-store=basic", "--use-mock-keychain", "--disable-component-update",
    "--disable-ipc-flooding-protection", "--disable-popup-blocking",
    "--unsafely-disable-devtools-self-xss-warnings", "--enable-unsafe-swiftshader",
  ],
};
const JOB_MS = 50000;
const WAIT_MS = 61 * 60000;

const descriptor = path.join(profile, "channel.json");

async function answers(channel) {
  return new Promise((resolve) => {
    const request = http.request({
      socketPath: channel.socket, path: "/ping", method: "POST",
      headers: { Authorization: "Bearer " + channel.secret },
    }, (response) => { response.resume(); resolve(response.statusCode === 200); });
    request.on("error", () => resolve(false));
    request.setTimeout(2000, () => { request.destroy(); resolve(false); });
    request.end("{}");
  });
}

// Only one host may own the profile; a second one started by a client that missed a ping leaves.
// The recorded process must also still answer, so a reused process id is not mistaken for it.
const lock = path.join(profile, "host.pid");
try {
  const holder = Number(await readFile(lock, "utf8"));
  if (holder && holder !== process.pid) {
    process.kill(holder, 0);
    if (await answers(JSON.parse(await readFile(descriptor, "utf8")))) process.exit(0);
  }
} catch { /* No live holder. */ }
await writeFile(lock, String(process.pid), { mode: 0o600 });

const secret = randomBytes(32).toString("hex");
const windows = process.platform === "win32";
const privateDir = windows ? null : await mkdtemp("/tmp/pooka-chrome-");
const socket = windows ? "\\\\.\\pipe\\pooka-chrome-" + randomUUID() : path.join(privateDir, "work.sock");
const waiting = new Map();
let reading = 0;
// One Chrome runs the profile at a time: headless for reads, or a window for the user.
let context = null;
let visible = false;
// A window the user asked to open stays theirs until they close its tabs.
let userOpened = false;
let ending = false;

async function shutdown() {
  if (ending) return;
  ending = true;
  server.close();
  for (const { timer } of waiting.values()) clearTimeout(timer);
  waiting.clear();
  try {
    const active = JSON.parse(await readFile(descriptor, "utf8"));
    if (active.secret === secret) await rm(descriptor, { force: true });
  } catch { /* Already replaced or gone. */ }
  try {
    if (Number(await readFile(lock, "utf8")) === process.pid) await rm(lock, { force: true });
  } catch { /* Already gone. */ }
  if (privateDir) await rm(privateDir, { recursive: true, force: true }).catch(() => {});
}

async function stop(code) {
  await Promise.race([closeChrome(), delay(10000)]);
  await shutdown();
  process.exit(code);
}

// Captures and window changes take turns, so switching Chrome never cuts another read short.
// A job that hangs ends this host; the next read starts a new one.
let turn = Promise.resolve();
function serial(work) {
  const result = turn.then(() => {
    if (ending) throw new Error("Host is closing");
    let timer;
    return Promise.race([
      work(),
      new Promise((_, reject) => {
        timer = setTimeout(() => {
          reject(new Error("Browser step did not finish"));
          void stop(1);
        }, JOB_MS);
      }),
    ]).finally(() => clearTimeout(timer));
  });
  turn = result.catch(() => {});
  return result;
}

async function closeChrome() {
  const current = context;
  context = null;
  visible = false;
  userOpened = false;
  if (current) await current.close().catch(() => {});
}

// Tabs other than the blank one Chrome starts with.
const openTabs = () => (context?.pages() ?? []).filter((page) => page.url() !== "about:blank");

function hideWhenUnused() {
  // A sign-in tab the user closed no longer waits; a chat read then starts anew.
  for (const [run, entry] of waiting) {
    if (!entry.page.isClosed()) continue;
    clearTimeout(entry.timer);
    waiting.delete(run);
  }
  // Back to headless once no sign-in waits and the user closed the tabs they opened.
  if (!visible || reading || waiting.size || ending) return;
  if (userOpened && openTabs().length) return;
  void serial(async () => {
    if (visible && !reading && !waiting.size && !(userOpened && openTabs().length)) await closeChrome();
  }).catch(() => {});
}

async function launch(show) {
  try {
    return await core.chromium.launchPersistentContext(userData, { ...LAUNCH, headless: !show });
  } catch {
    // The previous Chrome may still be releasing the profile.
    await delay(1000);
    return core.chromium.launchPersistentContext(userData, { ...LAUNCH, headless: !show });
  }
}

async function useChrome(show) {
  if (ending) throw new Error("Host is closing");
  if (context && visible === show) return context;
  await closeChrome();
  const current = await launch(show);
  if (ending) {
    await current.close().catch(() => {});
    throw new Error("Host is closing");
  }
  context = current;
  visible = show;
  current.on("page", (page) => page.on("close", hideWhenUnused));
  current.on("close", () => {
    if (context !== current) return; // Replaced on purpose.
    // The user quit the Chrome window or Chrome stopped: the next read starts a new host.
    context = null;
    void shutdown().catch(() => {});
  });
  return current;
}

// The window reuses Chrome's first blank tab, so closing the user's tab leaves no stray one.
async function windowTab() {
  const blank = context.pages().find((page) => page.url() === "about:blank");
  return blank ?? context.newPage();
}

function keepWaiting(run, page) {
  const prior = waiting.get(run);
  if (prior && prior.page !== page) {
    clearTimeout(prior.timer);
    void prior.page.close().catch(() => {});
  }
  const ticket = randomInt(1, 2 ** 31);
  const entry = { ticket, page };
  entry.timer = setTimeout(() => {
    if (waiting.get(run) !== entry) return;
    waiting.delete(run);
    void page.close().catch(() => {});
  }, WAIT_MS);
  waiting.set(run, entry);
  return ticket;
}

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

// Opens the page in a window on the same profile so the user signs in there.
async function handOver(input, result) {
  await useChrome(true);
  const page = await windowTab();
  await page.goto(input.url, { waitUntil: "load", timeout: 15000 }).catch(() => {});
  if (Date.now() > (input.deadline ?? Infinity)) {
    // The caller has given up; a window it cannot resume would only linger.
    await page.close().catch(() => {});
    return { status: "BROWSER_ERROR", reason: "timeout" };
  }
  await page.bringToFront();
  return { ...result, space: keepWaiting(input.run, page) };
}

async function capture(input) {
  reading += 1;
  try { return await captureOnce(input); } finally {
    reading -= 1;
    hideWhenUnused();
  }
}

async function captureOnce(input) {
  let page;
  const prior = input.space != null ? waiting.get(input.run) : undefined;
  if (input.space != null && (!prior || prior.ticket !== input.space || prior.page.isClosed())) {
    // The sign-in is saved in the profile, so a chat read whose tab is gone reads anew.
    if (input.mode !== "chat") return { status: "CHROME_TAB_CLOSED" };
    input = { ...input, space: null };
  }
  if (input.space != null) {
    waiting.delete(input.run);
    clearTimeout(prior.timer);
    page = prior.page;
  } else {
    // A window the user is signing in with is used as is; otherwise the read stays headless.
    await useChrome(visible && (waiting.size > 0 || userOpened));
    page = await context.newPage();
  }
  // Approved actions get the time the read leaves within this capture.
  const deadline = setTimeout(() => { void page?.close().catch(() => {}); }, input.actions?.length ? 44000 : 32000);
  let quiet;
  try {
    if (input.space == null) {
      quiet = await context.newCDPSession(page);
      await quiet.send("Page.addScriptToEvaluateOnNewDocument", { source: QUIET_PERMISSIONS });
      await page.goto(input.url, { waitUntil: "load", timeout: 15000 });
    } else if (input.mode === "chat" && page.url() !== input.url) {
      // After a sign-in a chat read opens the requested page in the same tab, then closes it.
      await page.goto(input.url, { waitUntil: "load", timeout: 15000 });
    }
    // `css=` keeps a selector in the CSS engine; the host refuses `>>` chaining and engine prefixes.
    // Each action checks its element's own document and then acts on that same handle, so a
    // navigation in between makes the action fail instead of finding a match on the new page.
    async function onHandle(locator, timeout, allowed, act) {
      const handle = await locator.elementHandle({ timeout });
      try {
        const address = await handle.evaluate(
          (element) => (element.isConnected && element.ownerDocument === document ? location.href : null),
        );
        if (address === null) throw new Error("Element is no longer in the page");
        allowed(address);
        await act(handle);
      } finally { await handle.dispose().catch(() => {}); }
    }
    const acted = input.actions?.length
      ? await runActions({
          click: (selector, timeout, allowed) =>
            onHandle(page.locator("css=" + selector), timeout, allowed, (handle) => handle.click({ timeout })),
          clickText: (text, timeout, allowed) =>
            onHandle(page.getByText(text, { exact: true }), timeout, allowed, (handle) => handle.click({ timeout })),
          resolve: (selector, timeout) => page.locator("css=" + selector).waitFor({ state: "visible", timeout }),
          fill: (selector, text, timeout, allowed) =>
            onHandle(page.locator("css=" + selector), timeout, allowed, (handle) => handle.fill(text, { timeout })),
          press: (key) => page.keyboard.press(key),
          wait: (ms) => page.waitForTimeout(ms),
          settle: (timeout) => page.waitForLoadState("load", { timeout }),
          url: () => page.url(),
        }, input)
      : null;
    const result = await read(page, input);
    if (acted) result.actions = acted;
    if (result.status === "WAITING_AUTH" || result.status === "WAITING_CAPTCHA") {
      if (input.space != null) {
        // Still not signed in: the same window stays with the user.
        const ticket = keepWaiting(input.run, page);
        page = null;
        return { ...result, space: ticket };
      }
      await quiet?.detach().catch(() => {});
      quiet = null;
      await page.close().catch(() => {});
      page = null;
      clearTimeout(deadline);
      return await handOver(input, result);
    }
    return result;
  } finally {
    clearTimeout(deadline);
    await quiet?.detach().catch(() => {});
    if (page) await page.close().catch(() => {});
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
    // A sign-in wait or a window the user opened keeps this host running.
    const idle = () => !userOpened && reading === 0 && waiting.size === 0;
    if (req.url === "/ping") result = { ready: !ending, version, idle: idle() };
    else if (req.url === "/retire") {
      result = { retired: !ending && idle() };
      if (result.retired) {
        // Checked again in turn, so a capture that arrived meanwhile keeps the host.
        void serial(async () => {
          if (idle()) {
            await closeChrome();
            await shutdown();
          }
        }).catch(() => {});
      }
    }
    else if (req.url === "/open") {
      result = await serial(async () => {
        await useChrome(true);
        userOpened = true;
        const page = await windowTab();
        await page.bringToFront();
        return { status: "CHROME_OPEN" };
      });
    } else if (req.url === "/capture") result = await serial(() => capture(JSON.parse(data)));
    else throw new Error("Unknown operation");
    res.end(JSON.stringify(result));
  } catch { res.end('{"status":"BROWSER_ERROR"}'); }
});
for (const signal of ["SIGTERM", "SIGINT"]) process.once(signal, () => { void stop(0); });
await new Promise((resolve, reject) => server.once("error", reject).listen(socket, resolve));
if (!windows) await chmod(socket, 0o600);
const temp = descriptor + "." + randomUUID();
await writeFile(temp, JSON.stringify({ socket, secret }), { mode: 0o600 });
await rename(temp, descriptor);
