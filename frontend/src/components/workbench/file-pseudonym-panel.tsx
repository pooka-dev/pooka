"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import { useId, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { apiClient } from "@/lib/api-client";
import { fieldClass, Notice } from "./shared";

const formats = ["txt", "md", "csv", "docx", "xlsx", "hwpx"];
const maxBytes = 3 * 1024 * 1024;
type Operation = "mask" | "verify" | "restore";
type Result = {
  operation: Operation;
  filename: string;
  changed: number;
  unresolved: number;
  sha256: string;
  data?: string;
};

function encode(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",", 2)[1] ?? "");
    reader.onerror = () => reject(new Error("선택한 파일을 읽을 수 없습니다."));
    reader.readAsDataURL(file);
  });
}

function download(result: Result) {
  if (!result.data) return;
  const bytes = Uint8Array.from(atob(result.data), (character) => character.charCodeAt(0));
  const url = URL.createObjectURL(new Blob([bytes]));
  const link = document.createElement("a");
  link.href = url;
  link.download = result.filename;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function FilePseudonymPanel({
  resolveRoom,
  open = true,
}: {
  resolveRoom: () => Promise<string>;
  open?: boolean;
}) {
  const ui = useWorkspaceText();
  const inputId = useId();
  const [file, setFile] = useState<File>();
  const [downloaded, setDownloaded] = useState(false);
  const format = file?.name.split(".").at(-1)?.toLowerCase();
  const error =
    file && (!format || !formats.includes(format) || file.size === 0 || file.size > maxBytes)
      ? new Error("3 MiB 이하의 비어 있지 않은 MD, TXT, CSV, DOCX, XLSX, HWPX를 선택하세요.")
      : undefined;
  const action = useMutation({
    retry: false,
    onMutate: () => setDownloaded(false),
    mutationFn: async (operation: Operation) => {
      if (!file || !format || error) throw error ?? new Error("파일을 선택하세요.");
      const roomId = await resolveRoom();
      const data = await encode(file);
      return apiClient.post<Result>(`/workbench/conversations/${roomId}/file-pseudonyms`, {
        operation,
        format,
        data,
      });
    },
  });
  const result = action.data;
  const hasUnsaved =
    action.isPending ||
    (Boolean(result?.data) && !downloaded) ||
    (open && Boolean(file) && !result);
  return (
    <section
      data-unsaved-draft={hasUnsaved || undefined}
      aria-label={ui("파일 가명 사본과 복원")}
      className="min-w-0 space-y-2"
    >
      <label className={fieldClass} htmlFor={inputId}>{ui("원본 또는 돌아온 사본")}
        <Input
          id={inputId}
          type="file"
          accept={formats.map((extension) => "." + extension).join(",")}
          disabled={action.isPending}
          onChange={(event) => {
            setFile(event.target.files?.[0]);
            setDownloaded(false);
            action.reset();
          }}
        />
      </label>
      <p className="text-meta text-muted-foreground">{ui("가명 사본은 같은 대화에서 복원할 수 있습니다.")}</p>
      <div className="flex flex-wrap gap-2">
        {[
          ["mask", ui("가명 사본 만들기")],
          ["verify", ui("가명 사본 검사")],
          ["restore", ui("원래 값 복원")],
        ].map(([operation, label]) => (
          <Button
            key={operation}
            type="button"
            size="sm"
            variant={operation === "mask" ? "default" : "outline"}
            disabled={!file || !!error || action.isPending}
            onClick={() => action.mutate(operation as Operation)}
          >
            {label}
          </Button>
        ))}
      </div>
      <Notice error={error ?? action.error} />
      {action.isPending && <p role="status">{ui("기기에서 파일 확인 중…")}</p>}
      {result && (
        <div role="status" className="space-y-2">
          <p>
            {result.operation === "mask"
              ? ui("가명 처리 {0}건 · 잔여 검사 통과", [result.changed])
              : result.operation === "verify"
                ? ui("가명 사본 검사 통과")
                : ui("복원 {0}건 · 확인이 필요한 표기 {1}건", [result.changed, result.unresolved])}
          </p>
          {result.data && (
            <Button
              type="button"
              size="decision"
              onClick={() => {
                download(result);
                setDownloaded(true);
              }}
            >
              {result.operation === "restore" ? ui("원래 값 파일 저장") : ui("가명 사본 저장")}
            </Button>
          )}
        </div>
      )}
    </section>
  );
}
