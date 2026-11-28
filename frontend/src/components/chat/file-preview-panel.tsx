"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import { useEffect, useState } from "react";
import { Download, ExternalLink } from "lucide-react";

import { Button } from "@/components/ui/button";
import { useSessionDock } from "@/components/workbench/session-dock";
import { useFilePreviewStore } from "@/stores";
import { getFileUrl } from "@/lib/file-api";
import { ChatDetailPanel } from "./chat-detail-panel";
import { FilePreviewCard, extOf, previewKind } from "./file-preview-card";

const DEFAULT_WIDTH = 480;
const MIN_WIDTH = 360;
const MAX_WIDTH = 1100;
const STORAGE_KEY = "filePreviewPanelWidth";

function clamp(n: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, n));
}

export function FilePreviewPanel() {
  const ui = useWorkspaceText();
  const file = useFilePreviewStore((s) => s.file);
  const invoker = useFilePreviewStore((s) => s.invoker);
  const close = useFilePreviewStore((s) => s.close);
  const dock = useSessionDock();
  const [preferredWidth, setPreferredWidth] = useState(DEFAULT_WIDTH);
  const maxWidth = Math.min(MAX_WIDTH, dock.availableWidth ?? MAX_WIDTH);
  const width = clamp(preferredWidth, MIN_WIDTH, Math.max(MIN_WIDTH, maxWidth));

  useEffect(() => {
    try {
      const stored = Number.parseInt(localStorage.getItem(STORAGE_KEY) ?? "", 10);
      if (Number.isFinite(stored)) setPreferredWidth(clamp(stored, MIN_WIDTH, MAX_WIDTH));
    } catch {
      // The panel still works when local preferences are unavailable.
    }
  }, []);

  const storeWidth = (next: number) => {
    const value = clamp(next, MIN_WIDTH, maxWidth);
    setPreferredWidth(value);
    try {
      localStorage.setItem(STORAGE_KEY, String(value));
    } catch {
      // Keep the requested width for this session.
    }
  };

  if (!file) return null;

  const inlineUrl = getFileUrl(file.id);
  const downloadUrl = `${inlineUrl}?disposition=attachment`;
  const ext = extOf(file.filename);
  const kind = previewKind(file.mime_type, ext);
  const canResize = dock.wide && maxWidth > MIN_WIDTH;
  const resize = canResize && (
    <input
      type="range"
      aria-label={ui("미리보기 너비 조절")}
      title={ui("미리보기 너비 조절")}
      min={MIN_WIDTH}
      max={maxWidth}
      value={width}
      onChange={(event) => storeWidth(event.currentTarget.valueAsNumber)}
      className="accent-primary focus-visible:outline-ring h-control-compact w-16 cursor-col-resize focus-visible:outline-2 focus-visible:outline-offset-2"
    />
  );

  return (
    <ChatDetailPanel
      invoker={invoker}
      title={file.filename}
      subtitle={ext ?? file.mime_type ?? undefined}
      width={width}
      docked={dock.wide}
      onClose={close}
      closeLabel={ui("미리보기 닫기")}
      resize={resize}
      actions={
        <>
          <Button asChild variant="ghost" size="icon-sm">
            <a
              href={inlineUrl}
              target="_blank"
              rel="noopener noreferrer"
              aria-label={ui("새 창에서 열기")}
            >
              <ExternalLink aria-hidden="true" />
            </a>
          </Button>
          <Button asChild variant="ghost" size="icon-sm">
            <a href={downloadUrl} aria-label={ui("다운로드")}>
              <Download aria-hidden="true" />
            </a>
          </Button>
        </>
      }
    >
      <div className="flex min-h-0 min-w-0 flex-1 flex-col">
        <FilePreviewCard
          kind={kind}
          url={inlineUrl}
          downloadUrl={downloadUrl}
          filename={file.filename}
          ext={ext}
        />
      </div>
    </ChatDetailPanel>
  );
}
