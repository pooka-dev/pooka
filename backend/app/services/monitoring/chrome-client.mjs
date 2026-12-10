// A short-lived client lets the scheduler restart while the user holds the Chrome tab.
import { spawn } from "node:child_process";
import { createHash } from "node:crypto";
import { mkdir, readFile } from "node:fs/promises";
import http from "node:http";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { setTimeout as delay } from "node:timers/promises";

async function call(channel, operation, payload) {
  return new Promise((resolve, reject) => {
    const request = http.request({
      socketPath: channel.socket, path: "/" + operation, method: "POST",
      headers: { Authorization: "Bearer " + channel.secret },
    }, response => {
      let body = "";
      response.setEncoding("utf8");
      response.on("data", chunk => {
        body += chunk;
        if (body.length > 3500000) response.destroy(new Error("Oversized browser response"));
      });
      response.on("error", reject);
      response.on("end", () => {
        try {
          if (response.statusCode !== 200) throw new Error("Browser request failed");
          resolve(JSON.parse(body));
        } catch (error) { reject(error); }
      });
    });
    request.on("error", reject);
    const remaining = (payload.deadline ?? Date.now() + 35000) - Date.now();
    const longest = payload.actions?.length ? 46000 : 35000;
    request.setTimeout(Math.max(1000, Math.min(longest, remaining)), () => request.destroy(new Error("Browser request expired")));
    request.end(JSON.stringify(payload));
  });
}

// The host outlives app restarts, so an update compares this hash to load its new scripts.
async function scriptVersion() {
  const hash = createHash("sha256");
  for (const name of ["chrome-host.mjs", "inspect-page.mjs"])
    hash.update(await readFile(fileURLToPath(new URL("./" + name, import.meta.url))));
  return hash.digest("hex").slice(0, 16);
}

async function main() {
  const chunks = [];
  for await (const chunk of process.stdin) chunks.push(chunk);
  const { profile, executable, ...input } = JSON.parse(Buffer.concat(chunks).toString());
  const descriptor = path.join(profile, "channel.json");
  const version = await scriptVersion();
  async function existing({ upgrade = false } = {}) {
    let channel;
    try {
      channel = JSON.parse(await readFile(descriptor, "utf8"));
      const state = await call(channel, "ping", {});
      if (!state.ready) return;
      if (!upgrade || state.version === version || !state.idle) return channel;
    } catch { return; /* The last profile window may have been closed. */ }
    // An idle host from an earlier version closes Chrome; wait until it is gone before reopening.
    try {
      if (!(await call(channel, "retire", {})).retired) return channel;
    } catch {
      // The old host may have exited on its own; reopen only if it no longer answers.
      try { await call(channel, "ping", {}); return channel; } catch { return; }
    }
    const until = Date.now() + 8000;
    while (Date.now() < until) {
      try { await call(channel, "ping", {}); } catch { return; }
      await delay(150);
    }
    throw Object.assign(new Error("Previous Chrome host did not close"), { reason: "chrome_start" });
  }
  let channel = await existing({ upgrade: input.space == null });
  if (!channel) {
    if (input.space != null && input.mode !== "chat") return { status: "CHROME_TAB_CLOSED" };
    // Chrome was quit during a sign-in; the sign-in is saved, so a chat read starts anew.
    input.space = null;
    await mkdir(profile, { recursive: true, mode: 0o700 });
    const host = fileURLToPath(new URL("./chrome-host.mjs", import.meta.url));
    const child = spawn(process.execPath, [host, profile, executable, version], {
      detached: true, stdio: "ignore", windowsHide: true,
    });
    child.unref();
    // The host may take up to 12 s to launch Chrome; wait for it within this capture's deadline.
    const until = Math.min(Date.now() + 16000, (input.deadline ?? Date.now() + 16000) - 1000);
    while (!channel && Date.now() < until) {
      await delay(125);
      channel = await existing();
    }
    if (!channel) throw Object.assign(new Error("Could not open Chrome profile"), { reason: "chrome_start" });
  }
  return call(channel, input.operation === "open" ? "open" : "capture", input);
}

try {
  console.log("POOKA_RESULT " + JSON.stringify(await main()));
} catch (error) {
  // Details go to the host's local log only; the result carries a fixed code.
  // Keep stderr under POSIX PIPE_BUF so it cannot interleave with stdout's POOKA_RESULT line.
  console.error(String(error?.stack ?? error).slice(0, 2048));
  const reason = error?.reason ?? (/expired/i.test(String(error?.message)) ? "timeout" : "chrome_request");
  console.log("\nPOOKA_RESULT " + JSON.stringify({ status: "BROWSER_ERROR", reason }));
}
