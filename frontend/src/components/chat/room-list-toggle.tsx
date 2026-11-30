"use client";

import { useEffect } from "react";
import { PanelLeftClose, PanelLeftOpen } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useWorkspaceText } from "@/lib/workspace-copy";
import { cn } from "@/lib/utils";
import { useChatSidebarStore } from "@/stores";
import { useWorkspaceViewStore } from "@/stores/workspace-view-store";
import styles from "./conversation-layout.module.css";

type Action = "open" | "expand" | "collapse";

function visibleToggle(action?: Action) {
  return Array.from(document.querySelectorAll<HTMLButtonElement>("[data-room-list-toggle]"))
    .find((button) => !button.disabled && button.getClientRects().length > 0 &&
      (!action || button.dataset.roomListToggle === action));
}

export function RoomListToggle({ action }: { action: Action }) {
  const ui = useWorkspaceText();
  const drawerOpen = useChatSidebarStore((state) => state.isOpen);
  const canToggle = useWorkspaceViewStore((state) => state.ready || state.loadError);
  const label = ui(action === "open" ? "채팅방 목록 열기" : action === "expand"
    ? "Expand conversations sidebar" : "Collapse conversations sidebar");
  const Icon = action === "collapse" ? PanelLeftClose : PanelLeftOpen;

  return (
    <Button type="button" size="icon-sm" variant="ghost"
      className={cn("shrink-0 pointer-coarse:size-11",
        action === "open" && styles.listOpener, action === "expand" && styles.listRestore)}
      data-room-list-toggle={action}
      data-room-list-opener={action === "open" || undefined}
      aria-label={label}
      title={`${label} (⌘B / Ctrl+B)`}
      aria-keyshortcuts="Meta+B Control+B"
      aria-expanded={action === "open" ? drawerOpen : action === "collapse"}
      aria-haspopup={action === "open" ? "dialog" : undefined}
      aria-controls={action !== "open" ? "workspace-conversations" : undefined}
      disabled={action !== "open" && !canToggle}
      onClick={(event) => {
        if (action === "open") {
          event.currentTarget.focus({ preventScroll: true });
          useChatSidebarStore.getState().open();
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
      const dialog = target?.closest('[role="dialog"]');
      if (dialog && !dialog.hasAttribute("data-room-list-drawer")) return;
      const sidebar = useChatSidebarStore.getState();
      const toggle = visibleToggle();
      if (!sidebar.isOpen && !toggle) return;

      event.preventDefault();
      if (sidebar.isOpen) sidebar.close();
      else toggle?.click();
    }
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, []);
}

export function RoomListOpener() {
  const collapsed = useWorkspaceViewStore((state) => state.sidebarCollapsed);
  return <><RoomListToggle action="open" />{collapsed && <RoomListToggle action="expand" />}</>;
}
