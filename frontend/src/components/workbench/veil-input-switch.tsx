"use client";

import { Button } from "@/components/ui/button";
import { useWorkspaceText } from "@/lib/workspace-copy";

export type VeilInputView = "masked" | "original";

export function VeilInputSwitch({
  view,
  onChange,
}: {
  view: VeilInputView;
  onChange: (view: VeilInputView) => void;
}) {
  const ui = useWorkspaceText();
  return (
    <div role="group" aria-label={ui("전송 내용 표시")} className="flex items-center gap-1 rounded-md border p-0.5">
      <Button type="button" size="compact" variant={view === "masked" ? "secondary" : "ghost"}
        aria-pressed={view === "masked"} onClick={() => onChange("masked")}>
        {ui("가명 전송값")}
      </Button>
      <Button type="button" size="compact" variant={view === "original" ? "secondary" : "ghost"}
        aria-pressed={view === "original"} onClick={() => onChange("original")}>
        {ui("원문")}
      </Button>
    </div>
  );
}
