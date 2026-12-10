"use client";

import type { DocumentTool, DocumentToolId, DocumentToolState } from "@/api/document-tools";
import { Button } from "@/components/ui/button";
import { useDesktopShell } from "@/components/workbench/desktop-setup-guide";
import { Notice, WorkbenchStatus, hintClass, sectionClass } from "@/components/workbench/shared";
import { useDocumentTools } from "@/domain/runtime/use-document-tools";
import { useWorkspaceText } from "@/lib/workspace-copy";

const PURPOSE: Record<DocumentToolId, { name: string; purpose: string }> = {
  officecli: { name: "Office 문서 (OfficeCLI)", purpose: "Word·Excel·PowerPoint 파일을 읽고, 대화의 작업 폴더에서 문서를 만들고 고칩니다." },
  kordoc: { name: "한글 문서 HWP·HWPX (kordoc)", purpose: "HWP·HWPX 첨부에서 본문을 Markdown으로 추출하고 쪽 미리보기를 만듭니다. 원본 파일은 그대로 둡니다." },
  archify: { name: "다이어그램 (Archify)", purpose: "구조도·흐름도 같은 다이어그램을 만들어 대화에 보여 줍니다." },
};

const STATE: Record<DocumentToolState, { label: string; tone: "success" | "neutral" | "warning" }> = {
  ready: { label: "사용 가능", tone: "success" },
  disabled: { label: "꺼짐", tone: "neutral" },
  missing: { label: "찾을 수 없음", tone: "warning" },
};

function ToolRow({ tool, desktop }: { tool: DocumentTool; desktop: boolean }) {
  const ui = useWorkspaceText();
  const meta = PURPOSE[tool.id];
  const state = STATE[tool.state];
  return (
    <li className="text-body min-w-0 space-y-1 border-t pt-2 first:border-t-0 first:pt-0" data-testid={`document-tool-${tool.id}`}>
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
        <span className="font-medium wrap-anywhere">{ui(meta.name)}</span>
        <WorkbenchStatus tone={state.tone}>{ui(state.label)}</WorkbenchStatus>
        {tool.version && <span className={hintClass}>{ui("버전 {0}", [tool.version])}</span>}
      </div>
      <p className={hintClass}>{ui(meta.purpose)}</p>
      {tool.state === "disabled" && (
        <p className={hintClass}>{ui("서버 설정 {0}이 꺼져 있어 에이전트가 이 도구를 쓰지 않습니다.", [tool.setting])}</p>
      )}
      {tool.state === "missing" && (desktop ? (
        <p className={hintClass}>{ui("설치본에 들어 있는 {0}을 찾지 못했습니다. 최신 설치 파일로 앱을 다시 설치하세요.", [tool.label])}</p>
      ) : (
        <p className={hintClass}>
          {ui("저장소 루트에서 다음 명령으로 고정된 버전을 설치한 뒤 다시 점검하세요.")}{" "}
          <code className="bg-muted rounded px-1 font-mono">{tool.install_target}</code>
        </p>
      ))}
    </li>
  );
}

/** Settings → Document tools: OfficeCLI, HWP/HWPX (kordoc) and Archify on this device. Read-only. */
export function DocumentToolSettings() {
  const ui = useWorkspaceText();
  const desktop = useDesktopShell();
  const tools = useDocumentTools();
  return (
    <section className={sectionClass} aria-labelledby="document-tools-title">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 id="document-tools-title" className="text-body font-semibold">{ui("문서 도구 점검")}</h3>
        <Button size="sm" variant="outline" disabled={tools.isFetching} onClick={() => tools.refetch()}>
          {ui("다시 점검")}
        </Button>
      </div>
      <p className={hintClass}>{ui("문서 도구는 이 기기에서만 실행되고, 대화의 작업 폴더 안 파일만 다룹니다. 앱에서 설치하거나 켜고 끌 수는 없습니다.")}</p>
      <Notice error={tools.error} />
      {tools.isPending && <p role="status" className={hintClass}>{ui("문서 도구를 확인하고 있습니다…")}</p>}
      {tools.data && (
        <ul className="space-y-2">
          {tools.data.items.map((tool) => <ToolRow key={tool.id} tool={tool} desktop={desktop} />)}
        </ul>
      )}
    </section>
  );
}
