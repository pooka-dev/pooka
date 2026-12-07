"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { useLocale, useTranslations } from "next-intl";
import { useConversations } from "@/hooks";
import { Button, ConfirmDialog, Input, Skeleton } from "@/components/ui";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { cn } from "@/lib/utils";
import { useChatSidebarStore, useCliRunGuardStore } from "@/stores";
import type { ConversationView } from "@/stores/chat-sidebar-store";
import {
  Archive,
  ArchiveRestore,
  Clock,
  Code2,
  MessageSquare,
  Ellipsis,
  Pencil,
  Share2,
  SquarePen,
  Orbit,
  Sparkles,
  Trash2,
  KeyRound,
  type LucideIcon,
} from "lucide-react";
import { APP_NAME, ROUTES } from "@/lib/constants";
import { GuardedLink } from "@/components/layout/guarded-link";
import { BrandMark } from "@/components/layout/brand-mark";
import { WorkspaceUtilities } from "./workspace-utilities";
import { RoomListToggle, useRoomListShortcut } from "./room-list-toggle";
import type { Conversation } from "@/types";
import { ShareDialog } from "./share-dialog";
import { useWorkspaceViewStore } from "@/stores/workspace-view-store";
import styles from "./conversation-layout.module.css";

type RoomEngine = NonNullable<NonNullable<Conversation["activity"]>["engine"]>;
const ENGINE_LABEL: Record<RoomEngine, string> = {
  claude: "Claude Code", codex: "Codex", agy: "Antigravity",
  anthropic: "Anthropic API", openai: "OpenAI API", google: "Google API",
};
const ENGINE_ICON: Record<RoomEngine, LucideIcon> = {
  claude: Sparkles, codex: Code2, agy: Orbit, anthropic: KeyRound, openai: KeyRound, google: KeyRound,
};

interface ConversationItemProps {
  conversation: Conversation;
  isActive: boolean;
  running?: boolean;
  onSelect: () => void;
  onDelete: () => void;
  onArchive: () => void;
  onUnarchive: () => void;
  onRename: (title: string) => void;
  onShare: (opener: HTMLButtonElement | null) => void;
}

function relativeRoomTime(value: string, locale: string) {
  const seconds = Math.floor((new Date(value).getTime() - Date.now()) / 1000);
  if (!Number.isFinite(seconds)) return "";
  const format = new Intl.RelativeTimeFormat(locale, { numeric: "auto", style: "short" });
  if (Math.abs(seconds) < 60) return format.format(0, "second");
  if (Math.abs(seconds) < 3600) return format.format(Math.trunc(seconds / 60), "minute");
  if (Math.abs(seconds) < 86400) return format.format(Math.trunc(seconds / 3600), "hour");
  return format.format(Math.trunc(seconds / 86400), "day");
}

function ConversationItem({
  conversation,
  isActive,
  running,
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
  const descriptionId = useId();
  const timeId = useId();
  const [isEditing, setIsEditing] = useState(false);
  const [editTitle, setEditTitle] = useState("");
  const [confirmDelete, setConfirmDelete] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const renameFinished = useRef(true);
  const menu = useRef<HTMLButtonElement>(null);
  const nextFocus = useRef<"rename" | "delete" | "share" | null>(null);
  const displayTitle = conversation.title || t("newConversation");
  const updated = conversation.updated_at || conversation.created_at;
  const date = new Date(updated).toLocaleString(ui.locale);
  const activity = conversation.activity;
  const engine = activity?.engine ? ENGINE_LABEL[activity.engine] : null;
  const EngineIcon = activity?.engine ? ENGINE_ICON[activity.engine] : MessageSquare;
  const pending = activity?.attention;
  const cells = activity?.changed_cells ?? 0;
  const status = pending === "document"
    ? cells ? ui("셀 {0}개 변경안 대기", [cells]) : ui("문서 검토 대기")
    : pending === "captcha" ? ui("CAPTCHA 확인 대기") : pending === "login" ? ui("포털 로그인 대기") : pending === "consent" ? ui("외부 전송 확인")
    : pending === "notice" ? ui("공지 확인 대기") : running ? ui("실행 중") : "";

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
          aria-label={displayTitle}
          aria-describedby={`${descriptionId} ${timeId}`}
          title={`${displayTitle} · ${date}`}
          className={cn(
            styles.roomAction,
            "text-body focus-visible:outline-ring grid min-w-0 grid-cols-[auto_minmax(0,1fr)] content-center items-start gap-x-2 rounded-md py-1 pr-1 pl-2 text-left focus-visible:outline-2 focus-visible:-outline-offset-2",
            isActive && "font-semibold",
          )}
          onClick={onSelect}
        >
          <EngineIcon aria-hidden="true" className="text-muted-foreground row-span-2 mt-[0.15em] size-[calc(7em/6)]" />
          <span className="flex min-w-0 items-baseline gap-1.5">
            <span className="min-w-0 truncate">{displayTitle}</span>
            {(pending || running) && <span aria-hidden="true" className={cn("size-1.5 shrink-0 self-center rounded-full", pending ? "bg-status-warning" : "bg-status-success")} />}
            <time id={timeId} dateTime={updated} className="text-meta text-muted-foreground ml-auto shrink-0 font-normal">{relativeRoomTime(updated, ui.locale)}</time>
          </span>
          <span id={descriptionId} className="text-meta text-muted-foreground flex min-w-0 items-center gap-1.5 font-normal empty:hidden">
            {engine && <span className={status ? "sr-only" : "min-w-0 truncate"}>{engine}</span>}
            {status && <span className={cn("min-w-0 truncate", pending && "text-status-warning")}>{status}</span>}
          </span>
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
      <ConfirmDialog
        open={confirmDelete}
        onOpenChange={setConfirmDelete}
        title={t("deleteConversation")}
        description={ko ? ui("‘{0}’ 채팅방을 삭제합니다.", [displayTitle]) : `Delete “${displayTitle}”?`}
        cancelLabel={ko ? ui("취소") : "Cancel"}
        confirmLabel={t("delete")}
        destructive
        returnFocus={menu.current}
        onConfirm={() => { setConfirmDelete(false); onDelete(); }}
      />
    </div>
  );
}


interface ConversationListProps {
  conversations: Conversation[];
  currentConversationId: string | null;
  isLoading: boolean;
  onSelect: (id: string) => void;
  onDelete: (id: string) => void;
  onArchive: (id: string) => void;
  onUnarchive: (id: string) => void;
  onRename: (id: string, title: string) => void;
  onLoadMore?: () => void;
  view: ConversationView;
  onView: (view: ConversationView) => void;
  scheduleActive?: boolean;
  onSchedule?: () => void;
  onShowConversations?: () => void;
  attention?: ReactNode;
  running?: boolean;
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
  onLoadMore,
  view,
  onView,
  scheduleActive,
  onSchedule,
  onShowConversations,
  attention,
  running,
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
            }} />
          )}
          {attention}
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
                  running={running && conversation.id === currentConversationId}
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
  compactMode?: boolean;
  scheduleActive?: boolean;
  onSchedule?: () => void;
  onShowConversations?: () => void;
  attention?: ReactNode;
}

export function ConversationSidebar({ className, width, docked = true, compactMode = true, scheduleActive, onSchedule, onShowConversations, attention }: ConversationSidebarProps) {
  const t = useTranslations("chat");
  const roomWidth = useWorkspaceViewStore((state) => state.roomWidth);
  const density = useWorkspaceViewStore((state) => state.density);
  const { isOpen, close, view, setView } = useChatSidebarStore();
  const aside = useRef<HTMLElement>(null);
  const compact = compactMode && !docked && isOpen;
  const visible = docked || compact;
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
    if (docked || !compactMode) close();
  }, [close, compactMode, docked]);
  useEffect(() => () => {
    const sidebar = useChatSidebarStore.getState();
    sidebar.close();
    sidebar.setView("active");
  }, []);
  // A running CLI attempt asks before the room changes (leaving stops it).
  const guard = useCliRunGuardStore((state) => state.guard);
  const running = useCliRunGuardStore((state) => state.busy);
  function closeCompactAfterNavigation() {
    if (!compact) return;
    close();
    requestAnimationFrame(() =>
      document.querySelector<HTMLElement>("[data-chat-room-heading]")?.focus({ preventScroll: true }));
  }
  const newChat = () => guard(() => {
    setView("active");
    onShowConversations?.();
    startNewChat();
    closeCompactAfterNavigation();
  });

  const listProps = {
    conversations,
    currentConversationId,
    isLoading,
    onSelect: (id: string) => guard(() => {
      onShowConversations?.();
      void selectConversation(id);
      closeCompactAfterNavigation();
    }),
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
    attention,
    running,
  };
  const newChatControl = (onClick: () => void) => (
    <Button data-workspace-new-chat type="button" size="icon-sm" variant="ghost"
      className="shrink-0 pointer-coarse:size-11" title={t("newChat")} aria-label={t("newChat")}
      onClick={onClick}>
      <SquarePen aria-hidden="true" />
    </Button>
  );

  useEffect(() => {
    if (compact) aside.current?.querySelector<HTMLElement>('[data-room-list-toggle="close"]')?.focus();
  }, [compact]);

  useEffect(() => {
    const element = aside.current;
    if (!compact || !element) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape" || event.isComposing || event.keyCode === 229 || event.defaultPrevented ||
        (event.target instanceof HTMLElement && event.target.hasAttribute("data-conversation-rename"))) return;
      event.preventDefault();
      close();
      requestAnimationFrame(() =>
        document.querySelector<HTMLElement>('[data-room-list-opener]')?.focus({ preventScroll: true }));
    };
    element.addEventListener("keydown", onKey);
    return () => element.removeEventListener("keydown", onKey);
  }, [close, compact]);

  return (
    <aside id="workspace-conversations" ref={aside} aria-label={t("conversations")}
      data-room-width={roomWidth} data-density={density} hidden={!visible}
      style={{ width: compact ? "min(42%, 15rem)" : width }}
      className={cn(styles.roomList, styles.sidebarSurface, "shrink-0 flex-col",
        compact && "border-workspace-divider border-r", visible && "flex", className)}>
      <div data-native-primary-toolbar data-workspace-toolbar="rooms"
        className={cn(styles.toolbar, "flex shrink-0 items-center gap-1 px-2")}>
        <GuardedLink href={ROUTES.DASHBOARD} data-app-brand-link
          className="focus-visible:outline-ring flex min-w-0 flex-1 items-center gap-1.5 rounded-sm text-heading focus-visible:outline-2">
          <BrandMark className="size-[1.2em]" />
          <span className="min-w-0 truncate">{APP_NAME}</span>
        </GuardedLink>
        <div data-room-titlebar-actions className="ml-auto flex shrink-0 items-center gap-1">
          {newChatControl(newChat)}
          <RoomListToggle action={compact ? "close" : "collapse"} />
        </div>
      </div>
      <ConversationList {...listProps} />
      <WorkspaceUtilities />
    </aside>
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
        "min-h-control focus-visible:outline-ring flex min-w-0 items-center gap-2.5 rounded-md px-2 py-1 text-left text-body focus-visible:outline-2 focus-visible:-outline-offset-2 pointer-coarse:min-h-11",
        active
          ? "bg-foreground/6 text-foreground font-medium"
          : "text-foreground hover:bg-muted",
      )}
    >
      <Icon className="text-muted-foreground size-[calc(4em/3)] shrink-0" aria-hidden="true" />
      <span className="min-w-0 wrap-anywhere">{label}</span>
    </button>
  );
}
