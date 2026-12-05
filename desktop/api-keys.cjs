const fs = require("node:fs");
const path = require("node:path");
const { randomUUID } = require("node:crypto");
const { requireWorkspace } = require("./workspace-view.cjs");

// Providers whose API keys can run chat (ADR 0028). Keys are encrypted with the OS keychain
// (safeStorage) and handed to the loopback backend only; the app screen never reads one back.
const ENGINES = ["anthropic", "openai", "google"];
const FILE = "api-keys.json";
const MAX_KEY = 512;

function readStore(profile) {
  try {
    const stored = JSON.parse(fs.readFileSync(path.join(profile, FILE), "utf8"));
    if (!stored || typeof stored !== "object" || Array.isArray(stored)) return {};
    return Object.fromEntries(ENGINES.filter((e) => typeof stored[e] === "string").map((e) => [e, stored[e]]));
  } catch {
    return {};
  }
}

function writeStore(profile, store) {
  const target = path.join(profile, FILE);
  const temp = target + "." + randomUUID();
  try {
    fs.writeFileSync(temp, JSON.stringify(store) + "\n", { mode: 0o600, flag: "wx" });
    fs.renameSync(temp, target);
  } catch {
    fs.rmSync(temp, { force: true });
    throw new Error("Could not save the API key");
  }
}

function createApiKeys({ profile, apiURL, appKey, safeStorage, fetch = globalThis.fetch }) {
  const send = (engine, init) =>
    fetch(`${apiURL}/api/v1/runtime/api-keys/${engine}`, {
      ...init,
      redirect: "error",
      headers: { "X-API-Key": appKey, "Content-Type": "application/json" },
    });

  async function reply(response) {
    const body = await response.json().catch(() => null);
    if (response.ok) return { status: body };
    const message = body?.error?.message;
    return { error: typeof message === "string" ? message : "API 키를 확인하지 못했습니다." };
  }

  return {
    /** Check a new key with its provider, then keep it encrypted. Returns status, never the key. */
    async save(engine, key) {
      if (!ENGINES.includes(engine) || typeof key !== "string" || !key.trim() || key.length > MAX_KEY)
        throw new Error("Invalid API key");
      if (!safeStorage.isEncryptionAvailable())
        return { error: "이 기기의 키체인을 쓸 수 없어 API 키를 저장하지 않았습니다." };
      const sealed = safeStorage.encryptString(key.trim()).toString("base64");
      const result = await reply(await send(engine, { method: "PUT", body: JSON.stringify({ key, verify: true }) }));
      if (result.error) return result;
      try {
        writeStore(profile, { ...readStore(profile), [engine]: sealed });
      } catch {
        // Not kept across restarts, so do not leave the runner connected for this run either.
        await send(engine, { method: "DELETE" }).catch(() => {});
        return { error: "API 키를 이 기기에 저장하지 못했습니다." };
      }
      return result;
    },
    /** Forget a key here and in the backend. Revoking it at the provider is the user's step. */
    async remove(engine) {
      if (!ENGINES.includes(engine)) throw new Error("Invalid API key");
      const store = readStore(profile);
      delete store[engine];
      writeStore(profile, store);
      return reply(await send(engine, { method: "DELETE" }));
    },
    /** Hand the saved keys to a freshly started backend, without calling the providers. */
    async load() {
      if (!safeStorage.isEncryptionAvailable()) return;
      for (const [engine, sealed] of Object.entries(readStore(profile))) {
        try {
          const key = safeStorage.decryptString(Buffer.from(sealed, "base64"));
          await send(engine, { method: "PUT", body: JSON.stringify({ key, verify: false }) });
        } catch {
          console.error(`Could not load the saved ${engine} API key.`);
        }
      }
    },
  };
}

function registerApiKeys(contents, origin, keys) {
  contents.ipc.handle("pooka:save-api-key", (event, engine, key) => {
    requireWorkspace(contents, origin, event);
    return keys.save(engine, key);
  });
  contents.ipc.handle("pooka:remove-api-key", (event, engine) => {
    requireWorkspace(contents, origin, event);
    return keys.remove(engine);
  });
}

module.exports = { ENGINES, createApiKeys, registerApiKeys, readStore };
