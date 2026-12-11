const fs = require("node:fs");
const path = require("node:path");
const { requireWorkspace } = require("./workspace-view.cjs");

const FILE = "extension-secrets.json";

function readStore(profile) {
  try {
    const raw = JSON.parse(fs.readFileSync(path.join(profile, FILE), "utf8"));
    return raw && typeof raw === "object" ? raw : {};
  } catch {
    return {};
  }
}

function writeStore(profile, store) {
  fs.mkdirSync(profile, { recursive: true });
  const target = path.join(profile, FILE);
  const tmp = target + ".tmp";
  fs.writeFileSync(tmp, JSON.stringify(store), { mode: 0o600 });
  fs.renameSync(tmp, target);
}

function validateValues(values) {
  if (!values || typeof values !== "object" || Array.isArray(values)) {
    throw new Error("Invalid secret values");
  }
  const entries = Object.entries(values);
  if (entries.length > 64) {
    throw new Error("Too many secret entries");
  }
  const clean = {};
  for (const [k, v] of entries) {
    if (typeof k !== "string" || !k.trim() || k.length > 128) {
      throw new Error("Invalid secret key");
    }
    if (typeof v !== "string" || v.length > 8192) {
      throw new Error("Invalid secret value");
    }
    clean[k.trim()] = v;
  }
  return clean;
}

function createExtensionSecrets({ profile, safeStorage, send }) {
  return {
    async save(slug, values) {
      if (!safeStorage.isEncryptionAvailable()) {
        throw new Error(
          "이 기기에서 안전 저장소를 사용할 수 없어 자격 증명을 저장할 수 없습니다.",
        );
      }
      if (typeof slug !== "string" || !/^[a-z0-9-]{1,160}$/.test(slug)) {
        throw new Error("Invalid extension slug");
      }
      const cleanValues = validateValues(values);
      // Push to backend first; rollback if persisting to disk fails (matches api-keys.cjs).
      const result = await send(slug, {
        method: "PUT",
        body: JSON.stringify({ values: cleanValues }),
      });
      const sealed = safeStorage.encryptString(JSON.stringify(cleanValues)).toString("base64");
      const store = readStore(profile);
      store[slug] = sealed;
      try {
        writeStore(profile, store);
      } catch (err) {
        await send(slug, { method: "DELETE" }).catch(() => {});
        throw err;
      }
      return result;
    },
    async remove(slug) {
      if (typeof slug !== "string" || !/^[a-z0-9-]{1,160}$/.test(slug)) {
        throw new Error("Invalid extension slug");
      }
      const store = readStore(profile);
      delete store[slug];
      writeStore(profile, store);
      return send(slug, { method: "DELETE" });
    },
    async load() {
      if (!safeStorage.isEncryptionAvailable()) return;
      for (const [slug, sealed] of Object.entries(readStore(profile))) {
        try {
          const parsed = JSON.parse(safeStorage.decryptString(Buffer.from(sealed, "base64")));
          await send(slug, { method: "PUT", body: JSON.stringify({ values: parsed }) });
        } catch {
          console.error(`Could not load saved secrets for extension ${slug}.`);
        }
      }
    },
  };
}

function registerExtensionSecrets(contents, origin, secrets) {
  contents.ipc.handle("pooka:save-extension-secrets", (event, slug, values) => {
    requireWorkspace(contents, origin, event);
    return secrets.save(slug, values);
  });
  contents.ipc.handle("pooka:remove-extension-secrets", (event, slug) => {
    requireWorkspace(contents, origin, event);
    return secrets.remove(slug);
  });
}

module.exports = { createExtensionSecrets, registerExtensionSecrets };
