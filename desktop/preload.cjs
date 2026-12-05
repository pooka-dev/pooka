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
  });
}
