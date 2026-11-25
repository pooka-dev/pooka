const { contextBridge } = require("electron");
const port = process.argv
  .find((arg) => arg.startsWith("--agent-kit-api-port="))
  ?.split("=")[1];
if (process.isMainFrame && /^[0-9]{1,5}$/.test(port || "")) {
  contextBridge.exposeInMainWorld("agentKitDesktop", { apiPort: Number(port) });
}
