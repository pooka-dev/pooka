"use client";

import { useState } from "react";
import { hancomPage } from "@/api/document-editor";
import { Button } from "@/components/ui/button";
import { getFileUrl } from "@/lib/file-api";
import { useWorkspaceText } from "@/lib/workspace-copy";
import { sectionClass } from "./shared";

export function HancomPreview({ room, document, filename, onClose }: {
  room: string;
  document: string;
  filename: string;
  onClose?: () => void;
}) {
  const [page, setPage] = useState(1);
  const [error, setError] = useState(false);
  const ui = useWorkspaceText();
  function navigate(next: number) { setPage(next); setError(false); }
  return (
    <section className={sectionClass}>
      {onClose && <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-heading font-semibold">{filename}</h3>
        <Button type="button" variant="ghost" onClick={onClose}>{ui("닫기")}</Button>
      </div>}
      <div className="flex flex-wrap items-center gap-2">
        <Button type="button" size="sm" variant="outline" disabled={page <= 1} onClick={() => navigate(page - 1)}>{ui("이전 페이지")}</Button>
        <span aria-live="polite">{ui("{0}쪽", [page])}</span>
        <Button type="button" size="sm" variant="outline" disabled={page >= 100 || error} onClick={() => navigate(page + 1)}>{ui("다음 페이지")}</Button>
        {onClose && <Button asChild size="sm" variant="outline">
          <a href={getFileUrl(document) + "?disposition=attachment"} download>{ui("업로드 원본 받기")}</a>
        </Button>}
      </div>
      {error ? <p role="status">{ui("페이지를 표시할 수 없습니다. 이전 페이지 또는 원본을 열 수 있습니다.")}</p> : (
        /* The authenticated image endpoint returns an isolated SVG with a safe content policy. */
        // eslint-disable-next-line @next/next/no-img-element
        <img key={page} src={hancomPage(room, document, page)} onError={() => setError(true)}
          alt={ui("{0} · {1}쪽", [filename, page])} className="mx-auto max-h-[36rem] max-w-full border bg-white object-contain" />
      )}
    </section>
  );
}
