"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import { useEffect, useRef, useState } from "react";
import { useLocale, useTranslations } from "next-intl";
import { useConversations } from "@/hooks";
import * as DialogPrimitive from "@radix-ui/react-dialog";
import { Button, Input, Skeleton } from "@/components/ui";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { DialogOverlay } from "@/components/ui/dialog";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { cn } from "@/lib/utils";
import { useChatSidebarStore, useCliRunGuardStore } from "@/stores";
import {
  Archive,
  ArchiveRestore,
  Clock,
  MessageSquare,
  Ellipsis,
  Pencil,
  Share2,
  SquarePen,
  Trash2,
  X,
  type LucideIcon,
} from "lucide-react";
import { APP_NAME, ROUTES } from "@/lib/constants";
import { GuardedLink } from "@/components/layout/guarded-link";
import { WorkspaceUtilities } from "./workspace-utilities";
import { RoomListToggle, useRoomListShortcut } from "./room-list-toggle";
import type { Conversation } from "@/types";
import { ShareDialog } from "./share-dialog";
import { useWorkspaceViewStore } from "@/stores/workspace-view-store";
import styles from "./conversation-layout.module.css";

interface ConversationItemProps {
  conversation: Conversation;
  isActive: boolean;
  onSelect: () => void;
  onDelete: () => void;
  onArchive: () => void;
  onUnarchive: () => void;
  onRename: (title: string) => void;
  onShare: (opener: HTMLButtonElement | null) => void;
}

function ConversationItem({
  conversation,
  isActive,
  onSelect,
  onDelete,
  onArchive,
  onUnarchive,
  onRename,
  onShare,
}: ConversationItemProps) {
  const ui = useWorkspaceText();
  const t = useTranslations("chat");
  const ko = useLocale() === "ko";
  const [isEditing, setIsEditing] = useState(false);
  const [editTitle, setEditTitle] = useState("");
  const [confirmDelete, setConfirmDelete] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const renameFinished = useRef(true);
  const menu = useRef<HTMLButtonElement>(null);
  const nextFocus = useRef<"rename" | "delete" | "share" | null>(null);
  const displayTitle = conversation.title || t("newConversation");
  const date = new Date(conversation.updated_at || conversation.created_at).toLocaleDateString(
    ko ? "ko" : undefined,
    { month: "short", day: "numeric" },
  );

  useEffect(() => {
    if (isEditing) input.current?.focus();
  }, [isEditing]);

  const finishRename = (save: boolean, restoreFocus: boolean) => {
    if (renameFinished.current) return;
    renameFinished.current = true;
    const title = editTitle.trim();
    if (save && title && title !== conversation.title) onRename(title);
    setIsEditing(false);
    if (restoreFocus) requestAnimationFrame(() => menu.current?.focus({ preventScroll: true }));
  };

  return (
    <div
      className={cn(
        styles.roomRow,
        "relative grid min-w-0 grid-cols-[minmax(0,1fr)_auto] items-center rounded-md pr-0.5",
        isActive ? "bg-accent text-accent-foreground" : "text-foreground hover:bg-muted",
      )}
      data-selected={isActive || undefined}
    >
      {isEditing ? (
        <Input
          ref={input}
          type="text"
          aria-label={t("renameConversation")}
          data-conversation-rename
          value={editTitle}
          onChange={(event) => setEditTitle(event.target.value)}
          onBlur={() => finishRename(true, false)}
          onKeyDown={(event) => {
            if (event.nativeEvent.isComposing || event.keyCode === 229) return;
            if (event.key === "Enter" || event.key === "Escape") {
              event.preventDefault();
              event.stopPropagation();
              finishRename(event.key === "Enter", true);
            }
          }}
        />
      ) : (
        <button
          type="button"
          aria-current={isActive ? "page" : undefined}
          title={`${displayTitle} · ${date}`}
          className={cn(
            styles.roomAction,
            "text-body focus-visible:outline-ring flex min-w-0 items-center rounded-md py-0.5 pr-1 pl-2 text-left focus-visible:outline-2 focus-visible:-outline-offset-2",
            isActive && "font-semibold",
          )}
          onClick={onSelect}
        >
          <span className="truncate">{displayTitle}</span>
        </button>
      )}
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button
            ref={menu}
            type="button"
            variant="ghost"
            size="icon-sm"
            aria-label={ko ? ui("{0} 채팅방 작업", [displayTitle]) : `Actions for ${displayTitle}`}
            className={cn(styles.rowMenu, "text-muted-foreground")}
          >
            <Ellipsis aria-hidden="true" />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent
          align="end"
          onCloseAutoFocus={(event) => {
            const action = nextFocus.current;
            nextFocus.current = null;
            if (!action) return;
            event.preventDefault();
            // Hand off focus after the menu's focus scope has closed.
            if (action === "rename") {
              renameFinished.current = false;
              setEditTitle(conversation.title || "");
              setIsEditing(true);
            } else if (action === "share") {
              onShare(menu.current);
            } else {
              setConfirmDelete(true);
            }
          }}
        >
          <DropdownMenuItem onSelect={() => (nextFocus.current = "rename")}>
            <Pencil aria-hidden="true" /> {t("rename")}
          </DropdownMenuItem>
          <DropdownMenuItem onSelect={() => (nextFocus.current = "share")}>
            <Share2 aria-hidden="true" /> {t("share")}
          </DropdownMenuItem>
          <DropdownMenuItem onSelect={conversation.is_archived ? onUnarchive : onArchive}>
            {conversation.is_archived ? (
              <ArchiveRestore aria-hidden="true" />
            ) : (
              <Archive aria-hidden="true" />
            )}
            {conversation.is_archived ? (ko ? ui("보관 해제") : "Restore") : t("archive")}
          </DropdownMenuItem>
          <DropdownMenuItem
            className="text-status-danger focus:text-status-danger"
            onSelect={() => (nextFocus.current = "delete")}
          >
            <Trash2 aria-hidden="true" /> {t("delete")}
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
      <AlertDialog open={confirmDelete} onOpenChange={setConfirmDelete}>
        <AlertDialogContent
          className="w-[calc(100%-2rem)]"
          onCloseAutoFocus={(event) => {
            event.preventDefault();
            menu.current?.focus({ preventScroll: true });
          }}
        >
          <AlertDialogTitle>{t("deleteConversation")}</AlertDialogTitle>
          <AlertDialogDescription className="text-body wrap-anywhere">
            {ko ? ui("‘{0}’ 채팅방을 삭제합니다.", [displayTitle]) : `Delete “${displayTitle}”?`}
          </AlertDialogDescription>
          <AlertDialogFooter>
            <AlertDialogCancel>{ko ? ui("취소") : "Cancel"}</AlertDialogCancel>
            <AlertDialogAction variant="destructive" onClick={onDelete}>
              {t("delete")}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}

type ConversationView = "active" | "archived";

interface ConversationListProps {
  conversations: Conversation[];
  currentConversationId: string | null;
  isLoading: boolean;
  onSelect: (id: string) => void;
  onDelete: (id: string) => void;
  onArchive: (id: string) => void;
  onUnarchive: (id: string) => void;
  onRename: (id: string, title: string) => void;
  onNavigate?: () => void;
  onLoadMore?: () => void;
  view: ConversationView;
  onView: (view: ConversationView) => void;
  scheduleActive?: boolean;
  onSchedule?: () => void;
  onShowConversations?: () => void;
}

function ConversationList({
  conversations = [],
  currentConversationId,
  isLoading,
  onSelect,
  onDelete,
  onArchive,
  onUnarchive,
  onRename,
  onNavigate,
  onLoadMore,
  view,
  onView,
  scheduleActive,
  onSchedule,
  onShowConversations,
}: ConversationListProps) {
  const t = useTranslations("chat");
  const [shareConversationId, setShareConversationId] = useState<string | null>(null);
  const shareOpener = useRef<HTMLButtonElement | null>(null);

  const restoreShareFocus = () => {
    const opener = shareOpener.current;
    shareOpener.current = null;
    requestAnimationFrame(() => {
      for (const target of [
        opener,
        ...document.querySelectorAll<HTMLButtonElement>("[data-workspace-new-chat]"),
        document.querySelector<HTMLElement>("[data-chat-room-heading]"),
      ]) {
        if (!target?.isConnected) continue;
        target.focus({ preventScroll: true });
        if (document.activeElement === target) break;
      }
    });
  };

  const all = conversations ?? [];
  const visible = all.filter((c) => (view === "active" ? !c.is_archived : c.is_archived));

  const handleSelect = (id: string) => {
    onSelect(id);
    onNavigate?.();
  };

  function loadMore(list: HTMLElement) {
    if (!isLoading && list.scrollHeight - list.scrollTop - list.clientHeight < 100) {
      onLoadMore?.();
    }
  }

  const isArchivedView = view === "archived";
  const ui = useWorkspaceText();

  return (
    <>
      <div className={cn(styles.sidebarBody, "scrollbar-thin flex min-h-0 flex-1 flex-col")}
        onScroll={(event) => loadMore(event.currentTarget)}>
        <nav aria-label={ui("채팅 탐색")} className="grid shrink-0 gap-0.5 px-2 pt-2">
          <SidebarDestination
            icon={MessageSquare}
            label={t("conversations")}
            active={!scheduleActive && view === "active"}
            onClick={() => { onView("active"); onShowConversations?.(); }}
          />
          <SidebarDestination
            icon={Archive}
            label={ui("Archived")}
            active={!scheduleActive && view === "archived"}
            onClick={() => { onView("archived"); onShowConversations?.(); }}
          />
          {onSchedule && (
            <SidebarDestination icon={Clock} label={ui("예약")} active={!!scheduleActive} onClick={() => {
              onSchedule();
              onNavigate?.();
            }} />
          )}
        </nav>

        <p className="text-meta text-muted-foreground mt-4 shrink-0 px-4 pb-1 wrap-anywhere">
          {ui(isArchivedView ? "보관된 대화" : "최근 대화")}
        </p>
        <div
          className={cn(styles.roomEntries, "scrollbar-thin min-h-0 flex-1 overflow-y-auto overscroll-contain px-2 pb-3")}
          onScroll={(event) => loadMore(event.currentTarget)}
        >
          {isLoading && conversations.length === 0 ? (
            <div className="space-y-2 py-2">
              {[1, 2, 3, 4].map((i) => (
                <Skeleton key={i} className="h-control w-full rounded-md" />
              ))}
            </div>
          ) : visible.length === 0 ? (
            <div className="px-2 py-3">
              <p className="text-meta text-muted-foreground">
                {isArchivedView ? ui("No archived conversations") : t("noConversations")}
              </p>
            </div>
          ) : (
            <div className="space-y-0.5">
              {visible.map((conversation) => (
                <ConversationItem
                  key={conversation.id}
                  conversation={conversation}
                  isActive={conversation.id === currentConversationId}
                  onSelect={() => handleSelect(conversation.id)}
                  onDelete={() => onDelete(conversation.id)}
                  onArchive={() => onArchive(conversation.id)}
                  onUnarchive={() => onUnarchive(conversation.id)}
                  onRename={(title) => onRename(conversation.id, title)}
                  onShare={(opener) => {
                    shareOpener.current = opener;
                    setShareConversationId(conversation.id);
                  }}
                />
              ))}
            </div>
          )}
        </div>
      </div>
      {shareConversationId && (
        <ShareDialog
          conversationId={shareConversationId}
          open={!!shareConversationId}
          onRestoreFocus={restoreShareFocus}
          onOpenChange={(open) => {
            if (!open) setShareConversationId(null);
          }}
        />
      )}
    </>
  );
}

interface ConversationSidebarProps {
  className?: string;
  width?: number;
  docked?: boolean;
  scheduleActive?: boolean;
  onSchedule?: () => void;
  onShowConversations?: () => void;
}

export function ConversationSidebar({ className, width, docked = true, scheduleActive, onSchedule, onShowConversations }: ConversationSidebarProps) {
  const ui = useWorkspaceText();
  const t = useTranslations("chat");
  const roomWidth = useWorkspaceViewStore((state) => state.roomWidth);
  const density = useWorkspaceViewStore((state) => state.density);
  const [view, setView] = useState<ConversationView>("active");
  const { isOpen, close } = useChatSidebarStore();
  const sidebarOpener = useRef<HTMLElement | null>(null);
  useRoomListShortcut();
  const {
    conversations,
    currentConversationId,
    isLoading,
    fetchConversations,
    fetchMoreConversations,
    selectConversation,
    deleteConversation,
    archiveConversation,
    unarchiveConversation,
    renameConversation,
    startNewChat,
  } = useConversations();

  useEffect(() => {
    fetchConversations();
  }, [fetchConversations]);
  useEffect(() => {
    if (docked) close();
  }, [close, docked]);
  useEffect(() => () => useChatSidebarStore.getState().close(), []);
  // A running CLI attempt asks before the room changes (leaving stops it).
  const guard = useCliRunGuardStore((state) => state.guard);
  const newChat = () => guard(() => {
    setView("active");
    onShowConversations?.();
    startNewChat();
  });

  const listProps = {
    conversations,
    currentConversationId,
    isLoading,
    onSelect: (id: string) => guard(() => { onShowConversations?.(); void selectConversation(id); }),
    onDelete: deleteConversation,
    onArchive: archiveConversation,
    onUnarchive: unarchiveConversation,
    onRename: renameConversation,
    onLoadMore: fetchMoreConversations,
    view,
    onView: setView,
    scheduleActive,
    onSchedule,
    onShowConversations,
  };
  const newChatControl = (onClick: () => void) => (
    <Button data-workspace-new-chat type="button" size="icon-sm" variant="ghost"
      className="shrink-0 pointer-coarse:size-11" title={t("newChat")} aria-label={t("newChat")}
      onClick={onClick}>
      <SquarePen aria-hidden="true" />
    </Button>
  );

  return (
    <>
      <aside
        id="workspace-conversations"
        aria-label={t("conversations")}
        data-room-width={roomWidth}
        data-density={density}
        hidden={!docked}
        style={{ width }}
        className={cn(
          styles.roomList,
          styles.sidebarSurface,
          "shrink-0 flex-col",
          docked && "flex",
          className,
        )}
      >
        <div data-native-primary-toolbar data-workspace-toolbar="rooms"
          className={cn(styles.toolbar, "flex shrink-0 items-center gap-1 px-2")}>
          <GuardedLink href={ROUTES.DASHBOARD} data-app-brand-link
            className="focus-visible:outline-ring min-w-0 flex-1 truncate rounded-sm text-sm font-semibold focus-visible:outline-2">
            {APP_NAME}
          </GuardedLink>
          <div data-room-titlebar-actions className="ml-auto flex shrink-0 items-center gap-1">
            {newChatControl(newChat)}
            <RoomListToggle action="collapse" />
          </div>
        </div>
        <ConversationList {...listProps} />
        <WorkspaceUtilities />
      </aside>

      <DialogPrimitive.Root open={isOpen} onOpenChange={(open) => !open && close()}>
        <DialogPrimitive.Portal>
          <DialogOverlay />
          <DialogPrimitive.Content
            aria-describedby={undefined}
            data-room-list-drawer
            data-room-width={roomWidth}
            data-density={density}
            className={cn(
              styles.roomList,
              styles.sidebarSurface,
              styles.roomDrawer,
              "border-workspace-divider fixed inset-y-0 left-0 z-50 flex flex-col border-r",
            )}
            onOpenAutoFocus={() => {
              sidebarOpener.current =
                document.activeElement instanceof HTMLElement ? document.activeElement : null;
            }}
            onCloseAutoFocus={(event) => {
              event.preventDefault();
              const opener = sidebarOpener.current;
              if (opener?.isConnected) {
                opener.focus({ preventScroll: true });
                if (document.activeElement === opener) return;
              }
              Array.from(document.querySelectorAll<HTMLElement>(
                '[data-room-list-toggle="collapse"], [data-chat-room-heading]',
              ))
                .find((heading) => heading.getClientRects().length > 0)?.focus({ preventScroll: true });
            }}
            onEscapeKeyDown={(event) => {
              // Radix handles Escape at document capture before the rename input.
              if (
                event.isComposing ||
                event.keyCode === 229 ||
                (event.target instanceof HTMLInputElement &&
                  event.target.hasAttribute("data-conversation-rename"))
              ) {
                event.preventDefault();
              }
            }}
          >
            <div data-workspace-toolbar="rooms" className={cn(styles.toolbar, "flex shrink-0 items-center gap-1 px-3")}>
              <DialogPrimitive.Title
                className="text-body min-w-0 flex-1 truncate font-semibold"
                title={t("conversations")}
              >
                {t("conversations")}
              </DialogPrimitive.Title>
              {newChatControl(() => { newChat(); close(); })}
              <DialogPrimitive.Close asChild>
                <Button
                  type="button"
                  size="icon-sm"
                  variant="ghost"
                  className="shrink-0 pointer-coarse:size-11"
                  aria-label={ui("Close conversations")}
                >
                  <X aria-hidden="true" />
                </Button>
              </DialogPrimitive.Close>
            </div>
            <ConversationList {...listProps} onNavigate={close} />
            <WorkspaceUtilities />
          </DialogPrimitive.Content>
        </DialogPrimitive.Portal>
      </DialogPrimitive.Root>
    </>
  );
}

function SidebarDestination({
  icon: Icon,
  label,
  active,
  onClick,
}: {
  icon: LucideIcon;
  label: string;
  active: boolean;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      onClick={(event) => {
        event.currentTarget.focus({ preventScroll: true });
        onClick();
      }}
      aria-pressed={active}
      className={cn(
        "min-h-control focus-visible:outline-ring flex min-w-0 items-center gap-2.5 rounded-md px-2 py-1 text-left text-sm focus-visible:outline-2 focus-visible:-outline-offset-2 pointer-coarse:min-h-11",
        active
          ? "bg-foreground/6 text-foreground font-medium"
          : "text-foreground hover:bg-muted",
      )}
    >
      <Icon className="text-muted-foreground size-4 shrink-0" aria-hidden="true" />
      <span className="min-w-0 wrap-anywhere">{label}</span>
    </button>
  );
}
