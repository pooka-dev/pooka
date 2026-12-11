import { NextRequest, NextResponse } from "next/server";
import { desktopBackendFetch } from "@/lib/desktop-backend-fetch";
import { workbenchBackendPath } from "@/lib/workbench-routes";

const MAX_JSON_BYTES = 5 * 1024 * 1024;
const MAX_PLUGIN_UPLOAD_BYTES = 52 * 1024 * 1024;

async function binaryBody(request: NextRequest, limitBytes: number): Promise<ArrayBuffer | null> {
  const reader = request.body?.getReader();
  if (!reader) return new ArrayBuffer(0);
  const chunks: Uint8Array[] = [];
  let size = 0;
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      size += value.byteLength;
      if (size > limitBytes) {
        await reader.cancel();
        return null;
      }
      chunks.push(value);
    }
    const merged = new Uint8Array(size);
    let offset = 0;
    for (const chunk of chunks) {
      merged.set(chunk, offset);
      offset += chunk.byteLength;
    }
    return merged.buffer;
  } finally {
    reader.releaseLock();
  }
}
async function smallBody(request: NextRequest) {
  const reader = request.body?.getReader();
  if (!reader) return "";
  const decoder = new TextDecoder();
  const chunks: string[] = [];
  let size = 0;
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      size += value.byteLength;
      if (size > MAX_JSON_BYTES) {
        await reader.cancel();
        return null;
      }
      chunks.push(decoder.decode(value, { stream: true }));
    }
    chunks.push(decoder.decode());
    return chunks.join("");
  } finally {
    reader.releaseLock();
  }
}

async function forward(request: NextRequest, { params }: { params: Promise<{ path: string[] }> }) {
  const path = workbenchBackendPath(request.method, (await params).path);
  if (!path) return NextResponse.json({ detail: "Unknown operation", code: "WORKBENCH_UNKNOWN_OPERATION" }, { status: 404 });
  const token = request.cookies.get("access_token")?.value;
  if (!token) return NextResponse.json({ detail: "로그인이 필요합니다.", code: "WORKBENCH_AUTH_REQUIRED" }, { status: 401 });
  const origin = request.headers.get("origin");
  if (
    request.method !== "GET" &&
    origin &&
    origin !== `${request.nextUrl.protocol}//${request.headers.get("host")}`
  ) {
    return NextResponse.json({ detail: "허용되지 않은 요청입니다.", code: "WORKBENCH_FORBIDDEN" }, { status: 403 });
  }
  try {
    const backend = process.env.BACKEND_URL || "http://127.0.0.1:8000";
    const target = new URL(path, backend);
    if (request.method === "POST" && /\/(resume|cancel)$/.test(path)) {
      const expectedRun = request.nextUrl.searchParams.get("expected_run");
      if (expectedRun !== null) target.searchParams.set("expected_run", expectedRun);
    }
    if (request.method === "GET" && path.endsWith("/documents/runs")) {
      for (const key of ["limit", "skip", "current_only"]) {
        const value = request.nextUrl.searchParams.get(key);
        if (value !== null) target.searchParams.set(key, value);
      }
    }
    if (request.method === "GET" && path.includes("/runtime/runner-usage/")) {
      if (request.nextUrl.searchParams.get("refresh") === "true") target.searchParams.set("refresh", "true");
    }
    if (request.method === "GET" && /\/artifacts\/[^/]+\/diff$/.test(path)) {
      for (const key of ["from", "to"]) {
        const value = request.nextUrl.searchParams.get(key);
        if (value !== null && /^[1-9][0-9]{0,4}$/.test(value)) target.searchParams.set(key, value);
      }
    }
    const sessionEvents = request.method === "GET" && path.endsWith("/events");
    const workbookFile = request.method === "GET" && (/\/(approved|draft)-file$/.test(path));
    if (sessionEvents) {
      const after = request.nextUrl.searchParams.get("after");
      if (after !== null && /^[0-9]{1,10}$/.test(after)) target.searchParams.set("after", after);
    }
    const isPluginUpload =
      request.method === "POST" &&
      path === "/api/v1/extensions/import-plugin" &&
      (request.headers.get("content-type") ?? "").toLowerCase().includes("multipart/form-data");
    let body: BodyInit | undefined;
    const forwardHeaders: Record<string, string> = { Authorization: `Bearer ${token}` };
    if (request.method !== "GET") {
      if (isPluginUpload) {
        const raw = await binaryBody(request, MAX_PLUGIN_UPLOAD_BYTES);
        if (raw === null) {
          return NextResponse.json(
            { detail: "플러그인 크기가 50 MB 한도를 초과했습니다.", code: "WORKBENCH_REQUEST_TOO_LARGE" },
            { status: 413 },
          );
        }
        body = raw;
        const origType = request.headers.get("content-type");
        if (origType) forwardHeaders["Content-Type"] = origType;
      } else {
        const textBody = await smallBody(request);
        if (textBody === null) {
          return NextResponse.json(
            { detail: "요청 크기가 5 MiB를 초과했습니다.", code: "WORKBENCH_REQUEST_TOO_LARGE" },
            { status: 413 },
          );
        }
        body = textBody;
        forwardHeaders["Content-Type"] = "application/json";
      }
    }
    const hancomPage = request.method === "GET" && /\/hancom\/[^/]+\/page\/[0-9]+$/.test(path);
    const monitorScreenshot = request.method === "GET" && /\/monitors\/runs\/[^/]+\/screenshot$/.test(path);
    const response = await desktopBackendFetch(target, {
      method: request.method,
      headers: forwardHeaders,
      body,
      cache: "no-store",
      redirect: "error",
      signal: request.signal,
    });
    if (!response.ok) {
      const error = await response.json().catch(() => null);
      const detail = [error?.detail, error?.error?.message, error?.message].find(
        (v) => typeof v === "string",
      );
      const code = [error?.error?.code, error?.code].find((value) => typeof value === "string");
      return NextResponse.json(
        { detail: detail ?? `요청을 완료하지 못했습니다 (${response.status}).`, code },
        { status: response.status, headers: { "Cache-Control": "private, no-store" } },
      );
    }
    return new NextResponse(response.body, {
      status: response.status,
      headers: {
        "Cache-Control": "private, no-store",
        "Content-Type": workbookFile
          ? "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
          : monitorScreenshot
            ? "image/png"
          : hancomPage
            ? "image/svg+xml"
            : (path.endsWith("/cli-chat") && request.method === "POST") || sessionEvents
            ? "application/x-ndjson"
            : "application/json",
        ...(monitorScreenshot && {
          "Content-Disposition": "inline",
          "Content-Security-Policy": "sandbox; default-src 'none'",
          "X-Content-Type-Options": "nosniff",
        }),
        ...(hancomPage && {
          "Content-Security-Policy": "sandbox; default-src 'none'; img-src data:; style-src 'none'",
          "X-Content-Type-Options": "nosniff",
        }),
        ...(workbookFile && {
          "Content-Disposition": response.headers.get("Content-Disposition") ?? "attachment",
          "X-Content-Type-Options": "nosniff",
        }),
      },
    });
  } catch {
    return NextResponse.json(
      { detail: "로컬 서버에 연결할 수 없습니다.", code: "WORKBENCH_UNAVAILABLE" },
      { status: 502, headers: { "Cache-Control": "private, no-store" } },
    );
  }
}

export { forward as GET, forward as POST, forward as PUT, forward as PATCH, forward as DELETE };
