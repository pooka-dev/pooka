/**
 * File upload API client for chat attachments.
 */

import { ApiError } from "./api-client";

export interface FileUploadResponse {
  id: string;
  filename: string;
  mime_type: string;
  size: number;
  file_type: string;
  /** Text extracted on this device, when the format has any. */
  parsed_text?: string | null;
}

export async function uploadFile(file: File, scheduleRoom?: string): Promise<FileUploadResponse> {
  const formData = new FormData();
  formData.append("file", file);
  if (scheduleRoom) formData.append("schedule_room", scheduleRoom);

  const response = await fetch("/api/files/upload", {
    method: "POST",
    body: formData,
  });

  if (!response.ok) {
    const error: { detail?: unknown; error?: { message?: unknown } } | null = await response
      .json()
      .catch(() => null);
    const message = [error?.detail, error?.error?.message].find(
      (value): value is string => typeof value === "string" && value.length > 0,
    );
    throw new ApiError(response.status, message ?? "Upload failed", error);
  }

  return response.json();
}

export function getFileUrl(fileId: string): string {
  return `/api/files/${fileId}`;
}
