"use client";

/**
 * The "office" A2UI catalog: components for documents the agent made with
 * OfficeCLI. The schema mirrors `backend/app/agents/catalogs/office_v1.json`
 * (catalog id https://agent-kit.local/catalogs/office/v1/catalog.json) —
 * change both together.
 */

import { useState } from "react";
import { z } from "zod";
import { Catalog } from "@a2ui/web_core";
import { CommonSchemas } from "@a2ui/web_core/v1_0";
import { createComponentImplementation } from "@a2ui/react";
import {
  Download,
  ExternalLink,
  FileSpreadsheet,
  FileText,
  Presentation,
  Eye,
  EyeOff,
} from "lucide-react";
import { OFFICE_CATALOG_ID, workspaceFileUrl, workspacePreviewUrl } from "@/lib/a2ui-protocol";
import { useConversationStore } from "@/stores";
import { useA2uiHost } from "./a2ui-context";

export const OfficeDocumentApi = {
  name: "OfficeDocument",
  schema: z.object({
    file: CommonSchemas.DynamicString,
    title: CommonSchemas.DynamicString.optional(),
    showPreview: CommonSchemas.DynamicBoolean.optional(),
  }),
};

function iconFor(file: string) {
  const ext = file.split(".").pop()?.toLowerCase();
  if (ext === "xlsx") return FileSpreadsheet;
  if (ext === "pptx") return Presentation;
  return FileText;
}

export function OfficeDocumentCard({
  file,
  title,
  showPreview = true,
}: {
  file: string;
  title?: string;
  showPreview?: boolean;
}) {
  const host = useA2uiHost();
  const storeConversationId = useConversationStore((s) => s.currentConversationId);
  const conversationId = host.conversationId ?? storeConversationId;
  const [previewOpen, setPreviewOpen] = useState(showPreview);
  const Icon = iconFor(file);
  const ext = file.split(".").pop()?.toUpperCase() ?? "";

  if (!conversationId) {
    return (
      <div className="text-muted-foreground rounded-xl border px-3 py-2 text-sm">
        {file} (open the conversation to view this document)
      </div>
    );
  }

  const previewUrl = workspacePreviewUrl(conversationId, file);
  const downloadUrl = workspaceFileUrl(conversationId, file);

  return (
    <div className="bg-card overflow-hidden rounded-xl border" data-testid="office-document">
      <div className="flex items-center gap-3 px-3 py-2.5">
        <span className="bg-brand/10 text-brand flex h-9 w-9 shrink-0 items-center justify-center rounded-lg">
          <Icon className="h-4.5 w-4.5" />
        </span>
        <div className="min-w-0 flex-1">
          <div className="truncate text-sm font-medium">{title || file}</div>
          <div className="text-muted-foreground truncate font-mono text-[10px] tracking-wider uppercase">
            {title ? `${file} · ` : ""}
            {ext}
          </div>
        </div>
        <div className="flex shrink-0 items-center gap-1">
          <button
            type="button"
            onClick={() => setPreviewOpen((v) => !v)}
            className="hover:bg-foreground/5 text-foreground/70 inline-flex h-8 w-8 items-center justify-center rounded-md"
            title={previewOpen ? "Hide preview" : "Show preview"}
            aria-label={previewOpen ? "Hide preview" : "Show preview"}
          >
            {previewOpen ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
          </button>
          <a
            href={previewUrl}
            target="_blank"
            rel="noopener noreferrer"
            className="hover:bg-foreground/5 text-foreground/70 inline-flex h-8 w-8 items-center justify-center rounded-md"
            title="Open preview in a new tab"
            aria-label="Open preview in a new tab"
          >
            <ExternalLink className="h-4 w-4" />
          </a>
          <a
            href={downloadUrl}
            download={file}
            className="bg-foreground text-background inline-flex h-8 items-center gap-1.5 rounded-md px-2.5 text-xs font-medium"
          >
            <Download className="h-3.5 w-3.5" />
            Download
          </a>
        </div>
      </div>
      {previewOpen && (
        <iframe
          title={`Preview of ${file}`}
          src={previewUrl}
          // The preview is OfficeCLI's HTML rendering of the document. It runs
          // scripts (KaTeX, slide scaling) but in an opaque origin: no cookies,
          // no access to this page. The backend adds a matching CSP.
          sandbox="allow-scripts"
          loading="lazy"
          className="block h-[420px] w-full border-t bg-white"
        />
      )}
    </div>
  );
}

export const OfficeDocument = createComponentImplementation(OfficeDocumentApi, ({ props }) => (
  <OfficeDocumentCard
    file={props.file ?? ""}
    title={props.title ?? undefined}
    showPreview={props.showPreview ?? true}
  />
));

export const officeCatalog = new Catalog(OFFICE_CATALOG_ID, "1.0", [OfficeDocument]);
