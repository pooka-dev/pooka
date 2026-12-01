"use client";

import { useEffect } from "react";
import { PanelLeftClose, PanelLeftOpen } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useWorkspaceText } from "@/lib/workspace-copy";
import { useChatSidebarStore } from "@/stores";
import { useWorkspaceViewStore } from "@/stores/workspace-view-store";

type Action = "open" | "close" | "expand" | "collapse";

function visibleToggle(action?: Action) {
  return Array.from(document.querySelectorAll<HTMLButtonElement>("[data-room-list-toggle]"))
    .find((button) => !button.disabled && button.getClientRects().length > 0 &&
      (!action || button.dataset.roomListToggle === action));
}

export function RoomListToggle({ action }: { action: Action }) {
  const ui = useWorkspaceText();
  const drawerOpen = useChatSidebarStore((state) => state.isOpen);
  const canToggle = useWorkspaceViewStore((state) => state.ready || state.loadError);
  const label = ui(action === "open" ? "채팅방 목록 열기" : action === "close" ? "Close conversations" :
    action === "expand" ? "Expand conversations sidebar" : "Collapse conversations sidebar");
  const Icon = action === "collapse" || action === "close" ? PanelLeftClose : PanelLeftOpen;

  return (
    <Button type="button" size="icon-sm" variant="ghost"
      className="shrink-0 pointer-coarse:size-11"
      data-room-list-toggle={action}
      data-room-list-opener={action === "open" || undefined}
      aria-label={label}
      title={`${label} (⌘B / Ctrl+B)`}
      aria-keyshortcuts="Meta+B Control+B"
      aria-expanded={action === "open" ? drawerOpen : action === "collapse" || action === "close"}
      aria-controls="workspace-conversations"
      disabled={(action === "expand" || action === "collapse") && !canToggle}
      onClick={(event) => {
        if (action === "open") {
          event.currentTarget.focus({ preventScroll: true });
          useChatSidebarStore.getState().open();
          return;
        }
        if (action === "close") {
          useChatSidebarStore.getState().close();
          requestAnimationFrame(() => visibleToggle("open")?.focus({ preventScroll: true }));
          return;
        }
        const view = useWorkspaceViewStore.getState();
        const sidebarCollapsed = action === "collapse";
        if (view.ready) view.setView({ sidebarCollapsed });
        else useWorkspaceViewStore.setState({ sidebarCollapsed });
        const nextAction = sidebarCollapsed ? "expand" : "collapse";
        requestAnimationFrame(() => (visibleToggle(nextAction) ?? visibleToggle("open"))
          ?.focus({ preventScroll: true }));
      }}>
      <Icon aria-hidden="true" />
    </Button>
  );
}

export function useRoomListShortcut() {
  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if (event.defaultPrevented || event.isComposing || event.repeat || event.shiftKey ||
        event.altKey || event.metaKey === event.ctrlKey || event.key.toLowerCase() !== "b") return;
      const target = event.target instanceof HTMLElement ? event.target : null;
      if (target?.isContentEditable || target?.closest('[role="menu"], [role="alertdialog"]')) return;
      if (event.ctrlKey && /Mac|iPhone|iPad/.test(navigator.platform) &&
        (target instanceof HTMLInputElement || target instanceof HTMLTextAreaElement)) return;
      if (target?.closest('[role="dialog"]')) return;
      const sidebar = useChatSidebarStore.getState();
      const toggle = visibleToggle(sidebar.isOpen ? "close" : undefined);
      if (!toggle) return;

      event.preventDefault();
      toggle.click();
    }
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, []);
}
