// A preview can fetch only the one document selected in the app.
const { randomBytes } = require("node:crypto");
const uuid = "[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}";
const resource = new RegExp(
  "^/api/(?:files/" +
    uuid +
    "|conversations/" +
    uuid +
    "/workspace/[^/]+(?:/preview)?)/?$",
  "i",
);

function isLocalDocument(raw, origin) {
  const url = new URL(raw);
  return (
    url.origin === origin &&
    resource.test(url.pathname) &&
    !/%(?:2f|5c)/i.test(url.pathname) &&
    !url.username &&
    !url.password
  );
}

async function openDocument(
  electron,
  parent,
  appSession,
  secret,
  target,
  title = "File preview",
  onClosed,
) {
  const previewSession = electron.session.fromPartition(
    "document-" + randomBytes(12).toString("hex"),
  );
  const url = new URL(target);
  url.hash = "";
  const allowed = url.href;
  previewSession.setPermissionRequestHandler((_w, _p, answer) => answer(false));
  previewSession.setPermissionCheckHandler(() => false);
  previewSession.webRequest.onBeforeRequest((request, answer) => {
    answer({
      cancel:
        request.url !== allowed && !/^(data|blob|about):/.test(request.url),
    });
  });
  previewSession.webRequest.onBeforeSendHeaders(async (request, answer) => {
    if (
      parent.isDestroyed() ||
      request.url !== allowed ||
      request.method !== "GET"
    )
      return answer({ cancel: true });
    try {
      const [cookie] = await appSession.cookies.get({
        url: allowed,
        name: "access_token",
      });
      if (parent.isDestroyed() || !cookie) return answer({ cancel: true });
      answer({
        requestHeaders: {
          ...request.requestHeaders,
          Cookie: "access_token=" + cookie.value,
          "x-agent-kit-session": secret,
        },
      });
    } catch {
      answer({ cancel: true });
    }
  });
  const child = new electron.BrowserWindow({
    parent,
    width: 980,
    height: 760,
    title,
    webPreferences: {
      session: previewSession,
      sandbox: true,
      contextIsolation: true,
      nodeIntegration: false,
    },
  });
  if (typeof onClosed === "function") child.on("closed", onClosed);
  child.webContents.setWindowOpenHandler(() => ({ action: "deny" }));
  child.webContents.on("will-navigate", (event, dest) => {
    if (dest !== allowed) event.preventDefault();
  });
  try {
    await child.loadURL(allowed);
  } catch {
    if (!child.isDestroyed()) child.close();
  }
}
module.exports = { isLocalDocument, openDocument };
