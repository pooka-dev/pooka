import type { Connect } from "vite";
import wire from "../../test-fixtures/phase-mocks/wire.json";

// Real file links navigate directly. Serve their synthetic bytes with the correct media type.
const downloads = new Map([
  ["/api/files/" + wire.image.source_file_id, "/api/files/evidence.txt"],
  ["/api/files/" + wire.image.redacted_file_id, "/api/files/redacted.png"],
]);
export const serveDownload: Connect.NextHandleFunction = (request, response, next) => {
  const file = downloads.get(request.url?.split("?", 1)[0] ?? "");
  if (file && (request.method === "GET" || request.method === "HEAD")) {
    request.url = file;
    if (file.endsWith(".txt")) response.setHeader("Content-Type", "text/plain; charset=utf-8");
  }
  next();
};
