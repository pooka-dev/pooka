// 제거 가능 테스트 — 필요 시 분리
//
// Test-only stand-in for the `ego-browser nodejs` command, built on Playwright's Chromium.
// It is NOT ego-lite: it has no user profile, no logins, no Space persistence, no agent cursor and
// no hand-off UI. It exposes only the TaskSpace and Page calls that the product script
// backend/app/services/monitoring/read-page.mjs uses, so that script runs here unmodified.
// Real ego-lite behaviour (same-Space login resume, the user's sessions) is verified separately.
//
//   node ego-browser.mjs <fixture.json> nodejs   < script   (the product adapter's call shape)
//   node ego-browser.mjs --probe                            (exit 0 when Chromium launches)
//
// Fixture fields:
//   documents        { url: { html } }  served for https://vendor.example/* only
//   space_id         the virtual Space id that taskSpace() allocates (default 1)
//   ax_static_text   when set, Accessibility.queryAXTree answers these StaticText names
//   network_events   when set, the CDP events observed after reload() (replayed, not real)
//   response_bodies  { requestId: text } answered by Network.getResponseBody in replay mode
//
// Every other request is aborted, so the page never reaches the network.

import { readFile } from "node:fs/promises";
import { chromium } from "playwright-core";

const SERVED_ORIGIN = "https://vendor.example";
const PROFILE_ID = "fixture-profile";
const LAUNCH = {
  headless: true,
  args: [
    // Any request that escapes routing fails to resolve instead of reaching a real host.
    "--host-resolver-rules=MAP * ~NOTFOUND",
    "--disable-background-networking",
    // WebRTC reaches IP literals over UDP (STUN) outside routing and name resolution. Allow
    // only proxied WebRTC, and point every proxied connection at a closed loopback port.
    "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
    "--proxy-server=http://127.0.0.1:9",
    "--proxy-bypass-list=<-loopback>",
  ],
};
const OBSERVED = [
  "Network.requestWillBeSent",
  "Network.responseReceived",
  "Network.loadingFinished",
  "Network.loadingFailed",
];

async function readStdin() {
  const chunks = [];
  for await (const chunk of process.stdin) chunks.push(chunk);
  return Buffer.concat(chunks).toString("utf8");
}

async function serve(route, fixture) {
  const url = route.request().url();
  if (!url.startsWith(SERVED_ORIGIN + "/")) return route.abort("blockedbyclient");
  // No redirects: Chromium follows a fulfilled 3xx outside routing. A different visited address
  // is represented by the document itself (history.replaceState, see __init__.py).
  const document = fixture.documents?.[url];
  if (typeof document?.html === "string")
    return route.fulfill({
      status: 200,
      contentType: "text/html; charset=utf-8",
      body: document.html,
    });
  return route.fulfill({ status: 404, contentType: "text/plain", body: "" });
}

class ShimPage {
  constructor(space, page, session, label) {
    this.space = space;
    this.page = page;
    this.session = session;
    this.label = label;
    this.buffer = [];
    this.replay = Array.isArray(space.fixture.network_events);
    if (!this.replay)
      for (const method of OBSERVED)
        session.on(method, (params) => this.buffer.push({ method, params }));
  }

  get spaceId() {
    return this.space.spaceId;
  }

  url() {
    return this.page.url();
  }

  goto(url, options) {
    return this.page.goto(url, options);
  }

  async reload(options) {
    await this.page.reload(options);
    if (this.replay) this.buffer.push(...structuredClone(this.space.fixture.network_events));
  }

  waitForLoadState(state = "load", options) {
    return this.page.waitForLoadState(state, options);
  }

  evaluate(fn, argument) {
    return this.page.evaluate(fn, argument);
  }

  async events() {
    return this.buffer.splice(0);
  }

  async cdp(method, params = {}) {
    const { fixture } = this.space;
    if (method === "Accessibility.queryAXTree" && Array.isArray(fixture.ax_static_text))
      return {
        nodes: fixture.ax_static_text.map((value, index) => ({
          nodeId: `shim-ax-${index}`,
          ignored: false,
          role: { type: "role", value: "StaticText" },
          name: { type: "computedString", value },
        })),
      };
    if (method === "Network.getResponseBody" && this.replay) {
      const body = fixture.response_bodies?.[params.requestId];
      if (typeof body !== "string") throw new Error("No resource with given identifier found");
      return { body, base64Encoded: false };
    }
    return this.session.send(method, params);
  }
}

class ShimSpace {
  constructor(context, fixture, ownership) {
    this.context = context;
    this.fixture = fixture;
    this.spaceId = fixture.space_id ?? 1;
    this.ownership = ownership;
    this.labelled = new Map();
    this.unlabelled = [];
  }

  async open(label) {
    const page = await this.context.newPage();
    const session = await this.context.newCDPSession(page);
    const wrapped = new ShimPage(this, page, session, label);
    if (label) this.labelled.set(label, wrapped);
    else this.unlabelled.push(wrapped);
    return wrapped;
  }

  page(label) {
    // As in ego-browser, the handle is always returned; using a missing label fails.
    return (
      this.labelled.get(label) ??
      new Proxy(
        {},
        {
          get(_target, name) {
            if (name === "label") return label;
            if (name === "then") return undefined;
            return () => Promise.reject(new Error(`EGO_PAGE_NOT_FOUND ${label}`));
          },
        },
      )
    );
  }

  async tabs() {
    const all = [...this.labelled.values(), ...this.unlabelled];
    return all.map((page, index) => ({
      label: page.label,
      page,
      targetId: `shim-target-${index}`,
      title: "",
      url: page.url(),
      active: index === all.length - 1,
      openedBy: page.label ? "agent" : "user",
    }));
  }

  async adopt(page) {
    this.unlabelled = this.unlabelled.filter((item) => item !== page);
    page.label = `p${this.labelled.size + 1}`;
    this.labelled.set(page.label, page);
    return page;
  }

  async handOff() {
    this.ownership = "agentDelegatedToUser";
  }

  async finish({ keep } = {}) {
    if (!Array.isArray(keep)) throw new Error("finish() requires keep");
    for (const page of [...this.labelled.values(), ...this.unlabelled])
      if (!keep.includes(page.label)) await page.page.close();
    this.ownership = "finished";
  }
}

async function main() {
  const [fixturePath, command] = process.argv.slice(2);
  if (fixturePath === "--probe") {
    const browser = await chromium.launch(LAUNCH);
    await browser.close();
    console.log("POOKA_SHIM_READY");
    return;
  }
  if (command !== "nodejs") throw new Error("only the nodejs command is emulated");
  const fixture = JSON.parse(await readFile(fixturePath, "utf8"));
  const script = await readStdin();
  const browser = await chromium.launch(LAUNCH);
  try {
    const context = await browser.newContext({ serviceWorkers: "block" });
    await context.route("**/*", (route) => serve(route, fixture));
    globalThis.profiles = async () => [{ id: PROFILE_ID, name: "Fixture" }];
    globalThis.taskSpace = async (_name, { profileId } = {}) => {
      if (profileId !== PROFILE_ID) throw new Error("EGO_PROFILE_NOT_FOUND");
      const space = new ShimSpace(context, fixture, "agent");
      await space.open("p1");
      return space;
    };
    globalThis.takeOverTaskSpace = async (spaceId) => {
      if (spaceId !== (fixture.space_id ?? 1)) throw new Error("EGO_SPACE_NOT_FOUND");
      // The user finished the manual step; their tab shows the page they returned to.
      const space = new ShimSpace(context, fixture, "agent");
      const tab = await space.open(undefined);
      const [first] = Object.keys(fixture.documents ?? {});
      if (first) await tab.goto(fixture.resume_url ?? first);
      return space;
    };
    // The product script is an ES module with top-level await, exactly as ego-browser runs it.
    await import("data:text/javascript;base64," + Buffer.from(script).toString("base64"));
  } finally {
    await browser.close();
  }
}

main().then(
  () => process.exit(0),
  (error) => {
    console.error(`browser shim failed: ${error?.message ?? error}`);
    process.exit(1);
  },
);
