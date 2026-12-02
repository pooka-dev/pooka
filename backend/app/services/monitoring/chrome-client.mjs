// A short-lived client lets the scheduler restart while the user holds the Chrome tab.
import { spawn } from "node:child_process";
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
        if (body.length > 1500000) response.destroy(new Error("Oversized browser response"));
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
    request.setTimeout(Math.max(1000, Math.min(35000, remaining)), () => request.destroy(new Error("Browser request expired")));
    request.end(JSON.stringify(payload));
  });
}

async function main() {
  const chunks = [];
  for await (const chunk of process.stdin) chunks.push(chunk);
  const { profile, executable, ...input } = JSON.parse(Buffer.concat(chunks).toString());
  const descriptor = path.join(profile, "channel.json");
  async function existing() {
    try {
      const channel = JSON.parse(await readFile(descriptor, "utf8"));
      if ((await call(channel, "ping", {})).ready) return channel;
    } catch { /* The last profile window may have been closed. */ }
  }
  let channel = await existing();
  if (!channel) {
    if (input.space != null) return { status: "CHROME_TAB_CLOSED" };
    await mkdir(profile, { recursive: true, mode: 0o700 });
    const host = fileURLToPath(new URL("./chrome-host.mjs", import.meta.url));
    const child = spawn(process.execPath, [host, profile, executable], {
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
  console.error(error?.stack ?? String(error));
  const reason = error?.reason ?? (/expired/i.test(String(error?.message)) ? "timeout" : "chrome_request");
  console.log("POOKA_RESULT " + JSON.stringify({ status: "BROWSER_ERROR", reason }));
}
