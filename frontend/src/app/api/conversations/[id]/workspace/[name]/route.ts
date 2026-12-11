import { desktopBackendFetch } from "@/lib/desktop-backend-fetch";
import { NextRequest, NextResponse } from "next/server";
import { backendWorkspaceQuery } from "@/lib/workspace-query";

const BACKEND_URL = process.env.BACKEND_URL || "http://127.0.0.1:8000";

/** Download one workspace file or open a PDF in the app's viewer. */
export async function GET(
  request: NextRequest,
  { params }: { params: Promise<{ id: string; name: string }> },
) {
  const { id, name } = await params;
  const accessToken = request.cookies.get("access_token")?.value;
  if (!accessToken) {
    return NextResponse.json({ detail: "Not authenticated" }, { status: 401 });
  }
  try {
    const sectionQuery = backendWorkspaceQuery(request.nextUrl.searchParams);
    if (sectionQuery === null) {
      return NextResponse.json({ detail: "Invalid folder" }, { status: 400 });
    }
    const response = await desktopBackendFetch(
      `${BACKEND_URL}/api/v1/conversations/${encodeURIComponent(id)}/workspace/${encodeURIComponent(name)}${sectionQuery}`,
      { headers: { Authorization: `Bearer ${accessToken}` }, cache: "no-store" },
    );
    if (!response.ok) {
      return NextResponse.json({ detail: "File not found" }, { status: response.status });
    }
    if (request.nextUrl.searchParams.get("preview") === "text") {
      const length = response.headers.get("content-length");
      if (!length || Number(length) > 1024 * 1024) {
        await response.body?.cancel();
        return NextResponse.json({ detail: "File is too large for inline preview" }, { status: 413 });
      }
    }
    const type = response.headers.get("content-type") || "application/octet-stream";
    const inlinePdf = request.nextUrl.searchParams.get("inline") === "pdf" &&
      type === "application/pdf" && name.toLowerCase().endsWith(".pdf");
    return new NextResponse(response.body, {
      headers: {
        "Content-Type": type,
        "Content-Disposition":
          inlinePdf ? "inline" : response.headers.get("content-disposition") ||
            `attachment; filename*=UTF-8''${encodeURIComponent(name)}`,
        "Cache-Control": "private, no-cache",
        "X-Content-Type-Options": "nosniff",
      },
    });
  } catch {
    return NextResponse.json({ detail: "Internal server error" }, { status: 500 });
  }
}
