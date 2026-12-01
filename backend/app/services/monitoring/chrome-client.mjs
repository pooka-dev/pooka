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
    request.setTimeout(35000, () => request.destroy(new Error("Browser request expired")));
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
    for (let attempt = 0; attempt < 80 && !channel; ++attempt) {
      await delay(125);
      channel = await existing();
    }
    if (!channel) throw new Error("Could not open Chrome profile");
  }
  return call(channel, input.operation === "open" ? "open" : "capture", input);
}

try {
  console.log("POOKA_RESULT " + JSON.stringify(await main()));
} catch {
  console.log('POOKA_RESULT {"status":"BROWSER_ERROR"}');
}
