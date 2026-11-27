const path = require("node:path");
const fs = require("node:fs/promises");
const { randomUUID } = require("node:crypto");
const { Readable } = require("node:stream");
const { pipeline } = require("node:stream/promises");
const { requireWorkspace } = require("./workspace-view.cjs");

const id = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

async function saveCopy(response, destination, profile) {
  const directory = await fs.realpath(path.dirname(destination));
  const relative = path.relative(await fs.realpath(profile), directory);
  if (relative === "" || (relative !== ".." && !relative.startsWith(".." + path.sep) && !path.isAbsolute(relative)))
    throw new Error("Choose a folder outside the POOKA profile");
  const target = path.join(directory, path.basename(destination));
  const temp = path.join(directory, ".pooka-copy-" + randomUUID());
  const file = await fs.open(temp, "wx", 0o600);
  let cleanupWarning = false;
  try {
    await pipeline(Readable.fromWeb(response.body), file.createWriteStream());
    // Publish only the complete copy. link atomically fails if the filename exists.
    await fs.link(temp, target);
  } finally {
    const reportCleanupFailure = () => { cleanupWarning = true; };
    await file.close().catch(reportCleanupFailure);
    await fs.rm(temp, { force: true }).catch(reportCleanupFailure);
  }
  return { path: target, cleanupWarning };
}

function registerApprovedExport(view, { origin, token, profile, dialog }) {
  const contents = view.webContents;
  let saving = false;
  contents.ipc.handle("pooka:save-approved-document", async (event, room, run, filename) => {
    requireWorkspace(contents, origin, event);
    if (typeof room !== "string" || typeof run !== "string" || !id.test(room) || !id.test(run) ||
        typeof filename !== "string" || filename.length > 255 || saving)
      throw new Error("Invalid approved document");
    saving = true;
    try {
      const stem = filename.replace(/\.xlsx$/i, "").replace(/[\\/:*?"<>|\x00-\x1f]/g, "_");
      const target = await dialog.showSaveDialog(view, {
        title: "확정본 사본 저장 · " + run.slice(0, 8),
        defaultPath: (stem || "확정본") + "-" + run.slice(0, 8) + ".xlsx",
        filters: [{ name: "Excel", extensions: ["xlsx"] }],
      });
      if (target.canceled || !target.filePath) return { cancelled: true };
      if (view.isDestroyed()) return { cancelled: true };
      requireWorkspace(contents, origin, event);
      const url = origin + "/api/workbench/conversations/" + room + "/documents/runs/" + run + "/approved-file";
      const response = await contents.session.fetch(url, {
        credentials: "include", redirect: "error", headers: { "x-agent-kit-session": token },
      });
      try {
        if (!response.ok || !response.body ||
            response.headers.get("Content-Type") !== "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
          throw new Error("The approved document is unavailable");
        const saved = await saveCopy(response, target.filePath, profile);
        return { cancelled: false, ...saved };
      } finally {
        if (response.body && !response.body.locked) await response.body.cancel().catch(() => {});
      }
    } catch (error) {
      if (error.code === "EEXIST") return { error: "이 이름의 파일이 있습니다. 다른 이름이나 폴더를 선택하세요." };
      if (error.code === "ENOTSUP" || error.code === "EOPNOTSUPP")
        return { error: "이 볼륨은 안전한 사본 저장을 지원하지 않습니다. 다른 폴더를 선택하세요." };
      return { error: "사본을 저장하지 못했습니다. 확정본과 저장 위치를 다시 확인하세요." };
    } finally {
      saving = false;
    }
  });
}

module.exports = { registerApprovedExport, saveCopy };
