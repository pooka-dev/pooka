"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import { useId, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { apiClient } from "@/lib/api-client";
import { getFileUrl, uploadFile } from "@/lib/file-api";
import { fieldClass, hintClass, Notice } from "./shared";

type LocalRedaction = {
  source_file_id: string;
  redacted_file_id: string;
  redacted_lines: number;
  total_lines: number;
};

export function ImageRedactionPanel({
  conversationId,
  onEvidence,
}: {
  conversationId: string;
  onEvidence: (id: string, filename: string) => void;
}) {
  const ui = useWorkspaceText();
  const inputId = useId();
  const [image, setImage] = useState<File>();
  const process = useMutation({
    retry: false,
    mutationFn: async (file: File) => {
      const saved = await uploadFile(file);
      return apiClient.post<LocalRedaction>(
        `/workbench/conversations/${conversationId}/documents/image-redactions`,
        { image_id: saved.id },
      );
    },
  });
  return (
    <details className="rounded-md border px-3 py-2">
      <summary className="cursor-pointer text-body font-medium">{ui("이미지 공지에서 근거 추출")}</summary>
      <div className="mt-3 space-y-3">
        <label htmlFor={inputId} className={fieldClass}>{ui("이미지 선택")}
          <Input
            id={inputId}
            type="file"
            accept="image/png,image/jpeg,image/webp"
            disabled={process.isPending}
            onChange={(event) => {
              setImage(event.target.files?.[0]);
              process.reset();
            }}
          />
        </label>
        <p className={hintClass}>{ui("기기에서 글을 읽고 민감정보가 있는 줄을 영구 가림합니다. AI에 넘길 근거에는 가린 값의 가명 표시만 남습니다. 가림 이미지와 추출한 글을 확인하세요.")}
        </p>
        <Button
          type="button"
          size="sm"
          variant="outline"
          disabled={!image || process.isPending}
          onClick={() => image && process.mutate(image)}
        >
          {process.isPending ? ui("기기에서 글 읽는 중…") : ui("글 읽고 가리기")}
        </Button>
        <Notice error={process.error} />
        {process.data && (
          <div className="space-y-2 text-body" role="status">
            <p>
              {ui("{0}줄 인식 · {1}줄 가림", [process.data.total_lines, process.data.redacted_lines])}
            </p>
            <div className="flex flex-wrap items-center gap-3">
              <a
                className="underline"
                target="_blank"
                rel="noreferrer"
                href={getFileUrl(process.data.redacted_file_id)}
              >{ui("가림 이미지 확인")}
              </a>
              <a
                className="underline"
                target="_blank"
                rel="noreferrer"
                href={getFileUrl(process.data.source_file_id)}
              >{ui("추출한 글 확인")}
              </a>
              <Button
                type="button"
                size="sm"
                onClick={() => onEvidence(process.data.source_file_id, ui("OCR-근거.txt"))}
              >{ui("근거로 사용")}
              </Button>
            </div>
          </div>
        )}
      </div>
    </details>
  );
}
