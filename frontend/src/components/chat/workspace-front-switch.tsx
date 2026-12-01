"use client";

import { Button } from "@/components/ui/button";
import { useWorkspaceLayout } from "@/components/layout/workspace-grid";
import { useWorkspaceText } from "@/lib/workspace-copy";

/** Shown while chat and the open work cannot share the window height; both stay mounted. */
export function WorkspaceFrontSwitch() {
  const ui = useWorkspaceText();
  const { arrangement, toolsOpen, front, setFront } = useWorkspaceLayout();
  if (arrangement !== "focus" || !toolsOpen) return null;
  return (
    <div role="group" aria-label={ui("채팅과 작업 보기")} className="bg-muted flex shrink-0 gap-0.5 rounded-md p-0.5">
      {(["chat", "work"] as const).map((value) => (
        <Button key={value} type="button" size="compact" variant={front === value ? "secondary" : "ghost"}
          aria-pressed={front === value} onClick={() => setFront(value)}>
          {ui(value === "chat" ? "채팅" : "작업")}
        </Button>
      ))}
    </div>
  );
}
