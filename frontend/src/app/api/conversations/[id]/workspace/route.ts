import { desktopBackendFetch } from "@/lib/desktop-backend-fetch";
import { NextRequest, NextResponse } from "next/server";

const BACKEND_URL = process.env.BACKEND_URL || "http://127.0.0.1:8000";

/** List the documents in a conversation's workspace. */
export async function GET(request: NextRequest, { params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  const accessToken = request.cookies.get("access_token")?.value;
  if (!accessToken) {
    return NextResponse.json({ detail: "Not authenticated" }, { status: 401 });
  }
  try {
    const response = await desktopBackendFetch(
      `${BACKEND_URL}/api/v1/conversations/${encodeURIComponent(id)}/workspace`,
      { headers: { Authorization: `Bearer ${accessToken}` }, cache: "no-store" },
    );
    const data = await response.json();
    return NextResponse.json(data, { status: response.status });
  } catch {
    return NextResponse.json({ detail: "Internal server error" }, { status: 500 });
  }
}
