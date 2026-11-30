import { desktopBackendFetch } from "@/lib/desktop-backend-fetch";
import { NextRequest, NextResponse } from "next/server";

const BACKEND_URL = process.env.BACKEND_URL || "http://127.0.0.1:8000";

export async function POST(request: NextRequest) {
  try {
    const accessToken = request.cookies.get("access_token")?.value;
    if (!accessToken) {
      return NextResponse.json({ detail: "Not authenticated" }, { status: 401 });
    }

    const formData = await request.formData();

    const room = formData.get("schedule_room");
    if (room !== null && (typeof room !== "string" || !/^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/i.test(room))) {
      return NextResponse.json({ detail: "Invalid room" }, { status: 400 });
    }
    const origin = request.headers.get("origin");
    if (room && origin && origin !== `${request.nextUrl.protocol}//${request.headers.get("host")}`) {
      return NextResponse.json({ detail: "Forbidden" }, { status: 403 });
    }
    formData.delete("schedule_room");
    const path = room ? `conversations/${room}/monitors/task-sources` : "files/upload";
    const response = await desktopBackendFetch(`${BACKEND_URL}/api/v1/${path}`, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${accessToken}`,
      },
      body: formData,
    });

    if (!response.ok) {
      const error = await response.json().catch(() => ({ detail: "Upload failed" }));
      return NextResponse.json(error, { status: response.status });
    }

    const data = await response.json();
    return NextResponse.json(data, { status: 201 });
  } catch {
    return NextResponse.json({ detail: "Internal server error" }, { status: 500 });
  }
}
