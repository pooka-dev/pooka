import { desktopBackendFetch } from "@/lib/desktop-backend-fetch";
import { NextRequest, NextResponse } from "next/server";
import { backendWorkspaceQuery } from "@/lib/workspace-query";

const BACKEND_URL = process.env.BACKEND_URL || "http://127.0.0.1:8000";

/**
 * OfficeCLI's HTML preview of a workspace document, embedded by the
 * OfficeDocument A2UI component in a sandboxed iframe. The backend's CSP
 * (`sandbox allow-scripts; connect-src 'none'; ...`) is passed through so the
 * page runs in an opaque origin even when opened directly; next.config.ts
 * exempts this path from the app-wide `frame-ancestors 'none'`.
 */
export async function GET(
  request: NextRequest,
  { params }: { params: Promise<{ id: string; name: string }> },
) {
  const { id, name } = await params;
  const accessToken = request.cookies.get("access_token")?.value;
  if (!accessToken) {
    return new NextResponse("Not authenticated", { status: 401 });
  }
  try {
    const sectionQuery = backendWorkspaceQuery(request.nextUrl.searchParams);
    if (sectionQuery === null) {
      return new NextResponse("Invalid folder", { status: 400 });
    }
    const response = await desktopBackendFetch(
      `${BACKEND_URL}/api/v1/conversations/${encodeURIComponent(id)}/workspace/${encodeURIComponent(name)}/preview${sectionQuery}`,
      { headers: { Authorization: `Bearer ${accessToken}` }, cache: "no-store" },
    );
    if (!response.ok) {
      const text = response.status === 404 ? "Document not found" : "Preview unavailable";
      return new NextResponse(text, { status: response.status });
    }
    return new NextResponse(await response.text(), {
      headers: {
        "Content-Type": "text/html; charset=utf-8",
        "Content-Security-Policy":
          response.headers.get("content-security-policy") ||
          "sandbox allow-scripts; default-src 'none'; frame-ancestors 'self'",
        "X-Frame-Options": "SAMEORIGIN",
        "Cache-Control": "private, no-cache",
      },
    });
  } catch {
    return new NextResponse("Internal server error", { status: 500 });
  }
}
