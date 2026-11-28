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
  ChevronLeft,
  ChevronRight,
  MessageSquare,
  MoreVertical,
  Pencil,
  Share2,
  SquarePen,
  Trash2,
  X,
} from "lucide-react";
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
        "group relative grid min-w-0 grid-cols-[minmax(0,1fr)_auto] items-center gap-1 rounded-md pr-1",
        isActive ? "bg-accent text-accent-foreground" : "text-muted-foreground hover:bg-muted",
      )}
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
            "text-body focus-visible:outline-ring flex min-w-0 items-center gap-2 rounded-md py-0.5 pr-1 pl-2 text-left focus-visible:outline-2 focus-visible:-outline-offset-2",
            isActive && "font-semibold",
          )}
          onClick={onSelect}
        >
          <MessageSquare className="size-4 shrink-0" aria-hidden="true" />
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
            <MoreVertical aria-hidden="true" />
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
  onNewChat: () => void;
  onNavigate?: () => void;
  onLoadMore?: () => void;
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
  onNewChat,
  onNavigate,
  onLoadMore,
}: ConversationListProps) {
  const t = useTranslations("chat");
  const [view, setView] = useState<ConversationView>("active");
  const [shareConversationId, setShareConversationId] = useState<string | null>(null);
  const shareOpener = useRef<HTMLButtonElement | null>(null);
  const newChatButton = useRef<HTMLButtonElement>(null);

  const restoreShareFocus = () => {
    const opener = shareOpener.current;
    shareOpener.current = null;
    requestAnimationFrame(() => {
      for (const target of [
        opener,
        newChatButton.current,
        document.querySelector<HTMLElement>("[data-chat-room-heading]"),
      ]) {
        if (!target?.isConnected) continue;
        target.focus({ preventScroll: true });
        if (document.activeElement === target) break;
      }
    });
  };

  const all = conversations ?? [];
  const activeCount = all.filter((c) => !c.is_archived).length;
  const archivedCount = all.filter((c) => c.is_archived).length;
  const visible = all.filter((c) => (view === "active" ? !c.is_archived : c.is_archived));

  const handleSelect = (id: string) => {
    onSelect(id);
    onNavigate?.();
  };

  const handleNewChat = () => {
    onNewChat();
    onNavigate?.();
  };

  const isArchivedView = view === "archived";
  const ui = useWorkspaceText();

  return (
    <>
      <div className="px-3 pt-3 pb-2">
        <button
          ref={newChatButton}
          type="button"
          onClick={handleNewChat}
          className="text-muted-foreground hover:text-foreground hover:bg-secondary h-control flex w-full items-center gap-2 rounded-md px-2 text-sm font-medium pointer-coarse:min-h-11"
        >
          <SquarePen className="h-4 w-4 shrink-0" />
          {t("newChat")}
        </button>
      </div>

      <div className="px-3 pb-2">
        <div className="bg-secondary/50 flex rounded-lg p-0.5">
          <ViewTab
            label={ui("Active")}
            count={activeCount}
            active={view === "active"}
            onClick={() => setView("active")}
          />
          <ViewTab
            label={ui("Archived")}
            count={archivedCount}
            active={view === "archived"}
            onClick={() => setView("archived")}
          />
        </div>
      </div>

      <div
        className="flex-1 scrollbar-thin overflow-y-auto px-3 pb-3"
        onScroll={(e) => {
          const el = e.currentTarget;
          if (!isLoading && el.scrollHeight - el.scrollTop - el.clientHeight < 100) {
            onLoadMore?.();
          }
        }}
      >
        {isLoading && conversations.length === 0 ? (
          <div className="space-y-2 py-2">
            {[1, 2, 3, 4].map((i) => (
              <Skeleton key={i} className="h-control w-full rounded-md" />
            ))}
          </div>
        ) : visible.length === 0 ? (
          <div className="flex flex-col items-center justify-center py-10 text-center">
            <span
              aria-hidden
              className="bg-muted text-muted-foreground mb-4 flex h-12 w-12 items-center justify-center rounded-full"
            >
              {isArchivedView ? (
                <Archive className="h-5 w-5" />
              ) : (
                <MessageSquare className="h-5 w-5" />
              )}
            </span>
            <p className="text-foreground text-sm font-medium">
              {isArchivedView ? ui("No archived conversations") : t("noConversations")}
            </p>
            <p className="text-muted-foreground mt-1 text-xs">
              {isArchivedView ? "Conversations you archive will appear here." : t("startNewChat")}
            </p>
          </div>
        ) : (
          <div className="space-y-1">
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
}

export function ConversationSidebar({ className }: ConversationSidebarProps) {
  const ui = useWorkspaceText();
  const t = useTranslations("chat");
  const roomWidth = useWorkspaceViewStore((state) => state.roomWidth);
  const density = useWorkspaceViewStore((state) => state.density);
  const [isCollapsed, setIsCollapsed] = useState(false);
  const { isOpen, close } = useChatSidebarStore();
  const sidebarOpener = useRef<HTMLElement | null>(null);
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
  // A running CLI attempt asks before the room changes (leaving stops it).
  const guard = useCliRunGuardStore((state) => state.guard);
  const newChat = () => guard(startNewChat);

  const listProps = {
    conversations,
    currentConversationId,
    isLoading,
    onSelect: (id: string) => guard(() => void selectConversation(id)),
    onDelete: deleteConversation,
    onArchive: archiveConversation,
    onUnarchive: unarchiveConversation,
    onRename: renameConversation,
    onNewChat: newChat,
    onLoadMore: fetchMoreConversations,
  };

  return (
    <>
      {isCollapsed ? (
        <div
          className={cn(
            styles.rail,
            "bg-background border-workspace-divider w-12 shrink-0 flex-col items-center border-r",
            className,
          )}
        >
          <div className="workspace-toolbar flex w-full shrink-0 items-center justify-center">
            <Button
              variant="ghost"
              size="sm"
              className="size-control p-0 pointer-coarse:size-11"
              onClick={() => setIsCollapsed(false)}
              aria-label={ui("Expand conversations sidebar")}
            >
              <ChevronRight className="h-4 w-4" aria-hidden />
            </Button>
          </div>
          <Button
            variant="ghost"
            size="sm"
            className="size-control mt-2 p-0 pointer-coarse:size-11"
            onClick={newChat}
            title={ui("New Chat")}
            aria-label={ui("New chat")}
          >
            <SquarePen className="h-4 w-4" aria-hidden />
          </Button>
        </div>
      ) : (
        <aside
          data-room-width={roomWidth}
          data-density={density}
          className={cn(
            styles.roomList,
            styles.sidebar,
            "bg-background border-workspace-divider shrink-0 flex-col border-r",
            className,
          )}
        >
          <div className="workspace-toolbar flex shrink-0 items-center gap-1 px-2">
            <h2
              className="text-body min-w-0 flex-1 truncate font-semibold"
              title={t("conversations")}
            >
              {t("conversations")}
            </h2>
            <Button
              variant="ghost"
              size="sm"
              className="size-control p-0 pointer-coarse:size-11"
              onClick={() => setIsCollapsed(true)}
              aria-label={ui("Collapse conversations sidebar")}
            >
              <ChevronLeft className="h-4 w-4" aria-hidden />
            </Button>
          </div>
          <ConversationList {...listProps} />
        </aside>
      )}

      <DialogPrimitive.Root open={isOpen} onOpenChange={(open) => !open && close()}>
        <DialogPrimitive.Portal>
          <DialogOverlay />
          <DialogPrimitive.Content
            aria-describedby={undefined}
            data-room-width={roomWidth}
            data-density={density}
            className={cn(
              styles.roomList,
              "bg-background border-workspace-divider fixed inset-y-0 left-0 z-50 flex flex-col border-r",
            )}
            onOpenAutoFocus={() => {
              sidebarOpener.current =
                document.activeElement instanceof HTMLElement ? document.activeElement : null;
            }}
            onCloseAutoFocus={(event) => {
              event.preventDefault();
              const opener = sidebarOpener.current;
              const target =
                opener?.isConnected && (opener.checkVisibility?.() ?? true)
                  ? opener
                  : document.querySelector<HTMLElement>("[data-chat-room-heading]");
              target?.focus({ preventScroll: true });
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
            <div className="workspace-toolbar flex shrink-0 items-center gap-1 px-2">
              <DialogPrimitive.Title
                className="text-body min-w-0 flex-1 truncate font-semibold"
                title={t("conversations")}
              >
                {t("conversations")}
              </DialogPrimitive.Title>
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
          </DialogPrimitive.Content>
        </DialogPrimitive.Portal>
      </DialogPrimitive.Root>
    </>
  );
}

function ViewTab({
  label,
  count,
  active,
  onClick,
}: {
  label: string;
  count: number;
  active: boolean;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={active}
      className={cn(
        "min-h-control-compact text-meta focus-visible:outline-ring flex min-w-0 flex-1 items-center justify-center gap-1 rounded-md px-2 font-medium focus-visible:outline-2 focus-visible:outline-offset-2 pointer-coarse:min-h-11",
        active
          ? "bg-card text-foreground shadow-raised"
          : "text-muted-foreground hover:text-foreground",
      )}
    >
      {label}
      <span className={cn("tabular-nums", active ? "text-foreground" : "text-muted-foreground")}>
        {count}
      </span>
    </button>
  );
}
