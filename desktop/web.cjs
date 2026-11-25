// Runs in Node with the standalone Next distribution, in its own process.
const fs = require("node:fs");
const path = require("node:path");
const http = require("node:http");
const { timingSafeEqual } = require("node:crypto");
const dir = process.cwd();
const secret = Buffer.from(
  process.env.AGENT_KIT_WEB_SESSION || process.env.AGENT_KIT_SESSION,
);
const nextPath = require.resolve("next", { paths: [dir] });
const config = JSON.parse(
  fs.readFileSync(path.join(dir, ".next/required-server-files.json")),
).config;
// Match the generated standalone entry point. Its trace omits build-time webpack modules.
process.env.__NEXT_PRIVATE_STANDALONE_CONFIG = JSON.stringify(config);
const next = require(nextPath)({
  dev: false,
  dir,
  conf: config,
  hostname: "127.0.0.1",
});

async function start() {
  await next.prepare();
  const handle = next.getRequestHandler();
  const server = http.createServer((req, res) => {
    const token = Buffer.from(String(req.headers["x-agent-kit-session"] || ""));
    if (token.length !== secret.length || !timingSafeEqual(token, secret)) {
      res.writeHead(403).end();
      return;
    }
    delete req.headers["x-agent-kit-session"];
    handle(req, res);
  });
  process.stdin.once("end", () => {
    server.close();
    server.closeAllConnections();
    process.exit(0);
  });
  process.stdin.resume();
  server.listen(0, "127.0.0.1", () =>
    console.log(
      "AGENTKIT_READY " + JSON.stringify({ port: server.address().port }),
    ),
  );
}
start().catch(() => process.exit(1));
