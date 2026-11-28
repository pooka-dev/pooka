const { test } = require("node:test");
const assert = require("node:assert/strict");
const { webkitGate, constrainWorkspace } = require("../webkit-web.cjs");

const origin = "http://127.0.0.1:43210";
const secret = Buffer.from("a".repeat(64));
const valid = {
  host: "127.0.0.1:43210",
  origin,
  "sec-fetch-site": "same-origin",
  cookie: "pooka_webkit_session=" + secret.toString() + "; access_token=workspace",
};

test("the WebKit gate authenticates one workspace cookie and strips it before Next", () => {
  const request = { headers: { ...valid } };
  assert.ok(webkitGate(request, origin, secret));
  assert.equal(request.headers.cookie, "access_token=workspace");
  for (const headers of [
    { cookie: "" },
    { cookie: "pooka_webkit_session=bad" },
    { cookie: valid.cookie + "; pooka_webkit_session=" + secret.toString() },
    { host: "127.0.0.1:43211" },
    { origin: "http://127.0.0.1:43211" },
    { "sec-fetch-site": "cross-site" },
    { "sec-fetch-site": "same-site" },
  ]) assert.ok(!webkitGate({ headers: { ...valid, ...headers } }, origin, secret));
});

test("route-specific CSP is combined with the workspace connection policy", () => {
  const headers = new Map();
  const response = { setHeader(key, value) { headers.set(key.toLowerCase(), value); } };
  constrainWorkspace(response, origin);
  response.setHeader("Content-Security-Policy", "script-src 'none'");
  const policies = headers.get("content-security-policy");
  assert.equal(policies[0], "script-src 'none'");
  assert.match(policies[1], /^connect-src 'self' ws:\/\/127\.0\.0\.1:43210;/);
  assert.ok(!policies[1].includes("ws:;"));
});
