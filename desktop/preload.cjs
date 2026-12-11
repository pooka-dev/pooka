const { contextBridge, ipcRenderer } = require("electron");
const port = process.argv
  .find((arg) => arg.startsWith("--agent-kit-api-port="))
  ?.split("=")[1];
if (process.isMainFrame && /^[0-9]{1,5}$/.test(port || "")) {
  contextBridge.exposeInMainWorld("agentKitDesktop", {
    apiPort: Number(port),
    nativeTitlebar: process.platform === "darwin",
    getWorkspaceView: () => ipcRenderer.invoke("pooka:get-workspace-view"),
    setWorkspaceView: (view) => ipcRenderer.invoke("pooka:set-workspace-view", view),
    saveApprovedDocument: (room, run, filename) =>
      ipcRenderer.invoke("pooka:save-approved-document", room, run, filename),
    saveApiKey: (engine, key) => ipcRenderer.invoke("pooka:save-api-key", engine, key),
    removeApiKey: (engine) => ipcRenderer.invoke("pooka:remove-api-key", engine),
    chooseFolder: (defaultPath) => ipcRenderer.invoke("pooka:choose-folder", defaultPath),
    openFolder: (targetPath) => ipcRenderer.invoke("pooka:open-folder", targetPath),
    haltArtifactFrame: (name) => ipcRenderer.invoke("pooka:halt-artifact-frame", name),
    onArtifactEscape: (listener) => {
      const handler = () => listener();
      ipcRenderer.on("pooka:artifact-escape", handler);
      return () => ipcRenderer.removeListener("pooka:artifact-escape", handler);
    },
    saveExtensionSecrets: (slug, values) =>
      ipcRenderer.invoke("pooka:save-extension-secrets", slug, values),
    removeExtensionSecrets: (slug) => ipcRenderer.invoke("pooka:remove-extension-secrets", slug),
  });
}
