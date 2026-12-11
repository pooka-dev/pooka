const fs = require("node:fs/promises");
const path = require("node:path");
const { requireWorkspace } = require("./workspace-view.cjs");

function registerWorkspaceFolders(view, { origin, dialog, shell }) {
  const contents = view.webContents;

  contents.ipc.handle("pooka:choose-folder", async (event, defaultPath) => {
    requireWorkspace(contents, origin, event);
    const options = {
      properties: ["openDirectory", "createDirectory"],
      ...(typeof defaultPath === "string" && defaultPath.trim() ? { defaultPath } : {}),
    };
    const result = await dialog.showOpenDialog(view, options);
    if (result.canceled || !result.filePaths.length) return { cancelled: true };
    return { cancelled: false, path: result.filePaths[0] };
  });

  contents.ipc.handle("pooka:open-folder", async (event, targetPath) => {
    requireWorkspace(contents, origin, event);
    if (typeof targetPath !== "string" || !targetPath.trim() || targetPath.length > 1024) {
      throw new Error("Invalid folder path");
    }
    const resolved = path.resolve(targetPath);
    const forbidden = [
      "/System",
      "/Library",
      "/etc",
      "/private/etc",
      "/usr",
      "/bin",
      "/sbin",
      "/var/db",
      "/var/log",
      "/var/root",
      "/private/var/db",
      "/private/var/log",
      "/private/var/root",
    ];
    if (
      resolved === path.dirname(resolved) ||
      resolved === "/var" ||
      resolved === "/private" ||
      resolved === "/private/var" ||
      forbidden.some((dir) => resolved === dir || resolved.startsWith(dir + path.sep))
    ) {
      return { ok: false, error: "Forbidden folder path" };
    }
    const stat = await fs.stat(resolved).catch(() => null);
    if (!stat || !stat.isDirectory()) {
      return { ok: false, error: "Folder not found" };
    }
    const err = await shell.openPath(resolved);
    return err ? { ok: false, error: err } : { ok: true };
  });
}

module.exports = { registerWorkspaceFolders };
