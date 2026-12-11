"use client";

import { FileText, PanelRightClose, PanelRightOpen } from "lucide-react";
import type { ArtifactInfo } from "@/api/artifacts";
import { Button } from "@/components/ui/button";
import { WorkbenchStatus } from "@/components/workbench/shared";
import { useWorkspaceText } from "@/lib/workspace-copy";

interface ArtifactCardProps {
  artifact: ArtifactInfo;
  justUpdated?: boolean;
  panelOpen: boolean;
  onTogglePanel: () => void;
}

export function ArtifactCard({
  artifact,
  justUpdated = false,
  panelOpen,
  onTogglePanel,
}: ArtifactCardProps) {
  const ui = useWorkspaceText();

  return (
    <div
      role="region"
      aria-label={`${ui("결과물")}: ${artifact.title}`}
      className="border-workspace-divider bg-card rounded-card flex flex-wrap items-center justify-between gap-2 border px-3 py-2"
    >
      <div className="flex min-w-0 items-center gap-2">
        <FileText aria-hidden="true" className="text-muted-foreground size-4 shrink-0" />
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="text-body truncate font-medium">{artifact.title}</span>
            <WorkbenchStatus tone="neutral">v{artifact.current_version}</WorkbenchStatus>
            {justUpdated && (
              <WorkbenchStatus tone="success">{ui("방금 갱신")}</WorkbenchStatus>
            )}
          </div>
          <p className="text-meta text-muted-foreground">
            {ui("결과물")} · {artifact.kind.toUpperCase()}
          </p>
        </div>
      </div>

      <Button type="button" size="compact" variant="outline" onClick={onTogglePanel}>
        {panelOpen ? (
          <>
            <PanelRightClose aria-hidden="true" className="size-3.5" />
            {ui("패널 접기")}
          </>
        ) : (
          <>
            <PanelRightOpen aria-hidden="true" className="size-3.5" />
            {ui("패널 열기")}
          </>
        )}
      </Button>
    </div>
  );
}
