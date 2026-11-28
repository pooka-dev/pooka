const http = require("node:http");
const { timingSafeEqual } = require("node:crypto");
const { readWorkspaceView, writeWorkspaceView } = require("./workspace-view.cjs");

const workspaceCookie = "pooka_webkit_session";
const socketPath = "/api/v1/ws/agent";
const viewPath = "/__pooka/workspace-view";

function webkitGate(request, origin, secret) {
  const headers = request.headers;
  if (
    headers.host !== new URL(origin).host ||
    (headers.origin !== undefined && headers.origin !== origin) ||
    (headers["sec-fetch-site"] && !["none", "same-origin"].includes(headers["sec-fetch-site"]))
  ) return false;
  const values = (headers.cookie || "").split(";").map((entry) => entry.trim());
  const matches = values.filter((entry) => entry.startsWith(workspaceCookie + "="));
  if (matches.length !== 1) return false;
  const supplied = Buffer.from(matches[0].slice(workspaceCookie.length + 1));
  if (supplied.length !== secret.length || !timingSafeEqual(supplied, secret)) return false;
  headers.cookie = values.filter((entry) => entry !== matches[0]).join("; ");
  return true;
}

function constrainWorkspace(response, origin) {
  const policy = `connect-src 'self' ws://${new URL(origin).host}; form-action 'self'; base-uri 'self'; object-src 'none'`;
  const set = response.setHeader;
  response.setHeader("Content-Security-Policy", policy);
  response.setHeader = function (name, value) {
    return set.call(this, name, name.toLowerCase() === "content-security-policy"
      ? [...(Array.isArray(value) ? value : [value]), policy] : value);
  };
}

function preferences(request, response, origin, profile) {
  if (request.url !== viewPath) return false;
  const reply = (status, value) => {
    response.writeHead(status, { "Content-Type": "application/json", "Cache-Control": "no-store" });
    response.end(JSON.stringify(value));
  };
  if (request.method === "GET") {
    try { reply(200, readWorkspaceView(profile)); }
    catch { reply(500, {}); }
  } else if (request.method === "PUT" && request.headers.origin === origin &&
             request.headers["content-type"] === "application/json") {
    let size = 0;
    const parts = [];
    request.on("data", (part) => {
      size += part.length;
      if (size <= 4096) parts.push(part);
    });
    request.on("end", () => {
      if (size > 4096) return reply(413, {});
      try {
        writeWorkspaceView(profile, JSON.parse(Buffer.concat(parts).toString()));
        reply(200, {});
      } catch { reply(400, {}); }
    });
  } else {
    reply(405, {});
  }
  return true;
}

function proxyAgentSocket(request, client, head, origin, secret, backend, backendSecret) {
  if (request.url?.split("?")[0] !== socketPath ||
      request.headers.origin !== origin ||
      request.headers["sec-websocket-version"] !== "13" ||
      !/^[A-Za-z0-9+/]{22}==$/.test(request.headers["sec-websocket-key"] || "") ||
      !webkitGate(request, origin, secret)) {
    client.end("HTTP/1.1 403 Forbidden\r\nConnection: close\r\n\r\n");
    return;
  }
  const upstream = http.request(new URL(request.url, backend), {
    headers: {
      connection: "Upgrade",
      upgrade: "websocket",
      origin,
      "sec-websocket-version": request.headers["sec-websocket-version"],
      "sec-websocket-key": request.headers["sec-websocket-key"],
      ...(request.headers["sec-websocket-protocol"] && {
        "sec-websocket-protocol": request.headers["sec-websocket-protocol"],
      }),
      "x-agent-kit-session": backendSecret,
    },
  });
  client.on("error", () => upstream.destroy());
  client.on("close", () => upstream.destroy());
  upstream.on("error", () => client.destroy());
  upstream.on("response", (response) => {
    response.destroy();
    client.end("HTTP/1.1 403 Forbidden\r\nConnection: close\r\n\r\n");
  });
  upstream.on("upgrade", (response, socket, initial) => {
    client.on("close", () => socket.destroy());
    socket.on("close", () => client.destroy());
    socket.on("error", () => client.destroy());
    const headers = [];
    for (let i = 0; i < response.rawHeaders.length; i += 2)
      headers.push(response.rawHeaders[i] + ": " + response.rawHeaders[i + 1]);
    client.write("HTTP/1.1 101 Switching Protocols\r\n" + headers.join("\r\n") + "\r\n\r\n");
    if (initial.length) client.write(initial);
    if (head.length) socket.write(head);
    client.pipe(socket).pipe(client);
  });
  upstream.end();
}

module.exports = { webkitGate, constrainWorkspace, preferences, proxyAgentSocket };
