const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const test = require("node:test");
const { createApiKeys } = require("./api-keys.cjs");

const KEY = "sk-ant-api03-SyntheticDesktopKey-9z8Y";

// Reversible stand-in for the OS keychain: the stored bytes must not contain the key.
const safeStorage = {
  isEncryptionAvailable: () => true,
  encryptString: (text) => Buffer.from([...Buffer.from(text)].map((b) => b ^ 0x5a)),
  decryptString: (buffer) => Buffer.from([...buffer].map((b) => b ^ 0x5a)).toString(),
};

function setup(t, respond) {
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), "pooka-keys-"));
  t.after(() => fs.rmSync(profile, { recursive: true, force: true }));
  const calls = [];
  const fetch = async (url, init) => {
    calls.push({ url, ...init, body: init.body && JSON.parse(init.body) });
    return respond(url, init);
  };
  const keys = createApiKeys({ profile, apiURL: "http://127.0.0.1:9", appKey: "app-key", safeStorage, fetch });
  return { profile, calls, keys };
}

const ok = (body) => new Response(JSON.stringify(body), { status: 200 });

test("a checked key is stored encrypted and only its status comes back", async (t) => {
  const { profile, calls, keys } = setup(t, () => ok({ engine: "anthropic", connected: true, hint: "9z8Y" }));
  const result = await keys.save("anthropic", KEY);
  assert.deepEqual(result, { status: { engine: "anthropic", connected: true, hint: "9z8Y" } });
  assert.equal(JSON.stringify(result).includes(KEY), false);
  assert.equal(calls[0].url, "http://127.0.0.1:9/api/v1/runtime/api-keys/anthropic");
  assert.equal(calls[0].headers["X-API-Key"], "app-key");
  assert.deepEqual(calls[0].body, { key: KEY, verify: true });
  const stored = fs.readFileSync(path.join(profile, "api-keys.json"), "utf8");
  assert.equal(stored.includes(KEY), false);
  if (process.platform !== "win32") assert.equal(fs.statSync(path.join(profile, "api-keys.json")).mode & 0o777, 0o600);

  // The next start hands the saved key to the backend without asking the provider again.
  calls.length = 0;
  await keys.load();
  assert.deepEqual(calls[0].body, { key: KEY, verify: false });
});

test("a refused key is not stored and the backend's reason is shown", async (t) => {
  const refused = { error: { code: "VALIDATION_ERROR", message: "키가 올바르지 않습니다." } };
  const { profile, keys } = setup(t, () => new Response(JSON.stringify(refused), { status: 422 }));
  assert.deepEqual(await keys.save("openai", KEY), { error: "키가 올바르지 않습니다." });
  assert.equal(fs.existsSync(path.join(profile, "api-keys.json")), false);
});

test("a key that cannot be written to disk is withdrawn from the backend", async (t) => {
  const { profile, calls, keys } = setup(t, () => ok({ engine: "openai", connected: true, hint: "9z8Y" }));
  fs.mkdirSync(path.join(profile, "api-keys.json"));
  assert.deepEqual(await keys.save("openai", KEY), { error: "API 키를 이 기기에 저장하지 못했습니다." });
  assert.deepEqual(calls.map((call) => call.method), ["PUT", "DELETE"]);
});

test("removing a key forgets it here and in the backend", async (t) => {
  const { profile, calls, keys } = setup(t, (url, init) =>
    ok({ engine: "google", connected: init.method !== "DELETE" }),
  );
  await keys.save("google", KEY);
  assert.deepEqual(await keys.remove("google"), { status: { engine: "google", connected: false } });
  assert.equal(calls.at(-1).method, "DELETE");
  assert.deepEqual(JSON.parse(fs.readFileSync(path.join(profile, "api-keys.json"), "utf8")), {});
});

test("no key is kept without the OS keychain, and unknown providers are refused", async (t) => {
  const { calls, keys } = setup(t, () => ok({}));
  const locked = createApiKeys({
    profile: os.tmpdir(), apiURL: "http://127.0.0.1:9", appKey: "app-key",
    safeStorage: { ...safeStorage, isEncryptionAvailable: () => false }, fetch: async () => ok({}),
  });
  assert.match((await locked.save("anthropic", KEY)).error, /키체인/);
  await assert.rejects(keys.save("../evil", KEY));
  await assert.rejects(keys.save("anthropic", "x".repeat(513)));
  assert.equal(calls.length, 0);
});
