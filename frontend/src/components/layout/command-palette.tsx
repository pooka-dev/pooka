"use client";

import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { useTranslations } from "next-intl";
import { Command } from "cmdk";
import {
  Activity,
  Bell,
  BookOpen,
  LayoutDashboard,
  LogOut,
  MessageSquare,
  Palette,
  Plus,
  Search,
  Settings,
  Shield,
  Slash,
  Star,
  UserCircle,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";

import { Dialog, DialogContent, DialogTitle } from "@/components/ui/dialog";
import { useAuth, useConversations } from "@/hooks";
import { useCliRunGuardStore } from "@/stores/cli-run-guard-store";
import { useChatSidebarStore } from "@/stores/chat-sidebar-store";
import { useFilePreviewStore } from "@/stores/file-preview-store";
import { apiClient } from "@/lib/api-client";
import { ROUTES } from "@/lib/constants";
import { useActiveRoute } from "@/lib/active-route";
import { isAppAdmin } from "@/lib/utils";
import { useSettingsViewStore } from "@/stores/settings-view-store";

interface ConversationItem {
  id: string;
  title: string | null;
  updated_at?: string | null;
}

export function CommandPalette() {
  const router = useRouter();
  const inChat = useActiveRoute()(ROUTES.CHAT);
  const t = useTranslations("nav");
  const paletteText = useTranslations("commandPalette");
  const { user, logout } = useAuth();
  const {
    conversations: savedConversations,
    fetchConversations,
    selectConversation,
    startNewChat,
  } = useConversations({ fetchList: false });
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState("");
  const [conversations, setConversations] = useState<ConversationItem[]>([]);
  const opener = useRef<HTMLElement | null>(null);
  const restoreFocus = useRef(true);
  const field = useRef<HTMLInputElement>(null);

  // Global ⌘K / Ctrl+K shortcut + a custom event so UI buttons can open it.
  useEffect(() => {
    const openHandler = (event?: Event) => {
      // The settings layer makes the frame inert; the palette would open unreachable behind it.
      if (open || useSettingsViewStore.getState().section) return;
      const element = event instanceof CustomEvent ? event.detail : document.activeElement;
      opener.current = element instanceof HTMLElement ? element : null;
      restoreFocus.current = true;
      setOpen(true);
    };
    const handler = (event: KeyboardEvent) => {
      if (
        !event.isComposing &&
        !event.repeat &&
        (event.metaKey || event.ctrlKey) &&
        event.key.toLowerCase() === "k"
      ) {
        event.preventDefault();
        // Another modal (a run guard confirm, a share dialog) keeps the keyboard; do not stack on it.
        if (!open && document.querySelector('[role="dialog"][data-state="open"], [role="alertdialog"]')) return;
        if (open) {
          setOpen(false);
          requestAnimationFrame(() => opener.current?.focus({ preventScroll: true }));
        }
        else openHandler();
      }
    };
    document.addEventListener("keydown", handler);
    window.addEventListener("command-palette:open", openHandler);
    return () => {
      document.removeEventListener("keydown", handler);
      window.removeEventListener("command-palette:open", openHandler);
    };
  }, [open]);

  useEffect(() => {
    if (!open) return;
    if (conversations.length > 0) return;
    apiClient
      .get<{ items: ConversationItem[] }>("/conversations?limit=10")
      .then((d) => setConversations(d.items))
      .catch(() => setConversations([]));
  }, [open, conversations.length]);

  const closeAnd = (action: () => void) => {
    // The action moves focus itself (or a confirm dialog takes it), so closing must not pull it back.
    restoreFocus.current = false;
    setOpen(false);
    const guard = useCliRunGuardStore.getState();
    if (guard.busy || useFilePreviewStore.getState().dirty) requestAnimationFrame(() => guard.guard(action));
    else action();
  };
  const go = (href: string) => closeAnd(() => {
    useChatSidebarStore.getState().close();
    router.push(href);
  });
  const openConversation = (id?: string) => {
    if (!inChat) {
      go(id ? `${ROUTES.CHAT}?id=${id}` : ROUTES.CHAT);
      return;
    }
    closeAnd(() => {
      useChatSidebarStore.getState().close();
      useChatSidebarStore.getState().setScheduleOpen(false);
      if (id) {
        void selectConversation(id);
        if (!savedConversations.some((conversation) => conversation.id === id)) {
          void fetchConversations();
        }
      } else {
        void startNewChat();
      }
    });
  };

  // A centered dialog above the workspace: searching and moving happen here, and the grid stays as it was.
  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogContent
        className="top-[15vh] flex max-h-[70vh] max-w-xl translate-y-0 flex-col gap-0 overflow-hidden p-0"
        aria-describedby={undefined}
        onOpenAutoFocus={(event) => {
          event.preventDefault();
          field.current?.focus();
        }}
        onCloseAutoFocus={(event) => {
          event.preventDefault();
          if (restoreFocus.current) opener.current?.focus({ preventScroll: true });
        }}
      >
        <DialogTitle className="sr-only">{paletteText("title")}</DialogTitle>
          <Command label={paletteText("search")} className="flex min-h-0 flex-1 flex-col">
            <div className="flex shrink-0 items-center gap-2 border-b p-3 pr-12">
              <Search className="text-muted-foreground size-4 shrink-0" aria-hidden="true" />
              <Command.Input
                ref={field}
                value={search}
                onValueChange={setSearch}
                placeholder={paletteText("search")}
                className="min-h-control border-input focus-visible:outline-ring text-body placeholder:text-muted-foreground min-w-0 flex-1 rounded-md border px-3 focus-visible:outline-2 focus-visible:outline-offset-2"
              />
            </div>

            <Command.List className="min-h-0 overflow-y-auto p-2">
              <Command.Empty className="text-muted-foreground text-body px-3 py-4 text-center">
                {paletteText("empty")}
              </Command.Empty>

              <Group heading={paletteText("actions")}>
                <PaletteItem
                  icon={Plus}
                  label={paletteText("newChat")}
                  onSelect={() => openConversation()}
                />
              </Group>

              {conversations.length > 0 && (
                <Group heading={paletteText("recent")}>
                  {conversations.slice(0, 8).map((c) => (
                    <PaletteItem
                      key={c.id}
                      icon={MessageSquare}
                      label={c.title?.trim() || paletteText("untitled")}
                      onSelect={() => openConversation(c.id)}
                    />
                  ))}
                </Group>
              )}

              <Group heading={t("navigate")}>
                <PaletteItem
                  icon={LayoutDashboard}
                  label={t("dashboard")}
                  onSelect={() => go(ROUTES.DASHBOARD)}
                />
                <PaletteItem
                  icon={MessageSquare}
                  label={t("chat")}
                  onSelect={() => go(ROUTES.CHAT)}
                />
                <PaletteItem
                  icon={UserCircle}
                  label={t("profile")}
                  onSelect={() => go(ROUTES.PROFILE)}
                />
                <PaletteItem
                  icon={Settings}
                  label={t("settings")}
                  onSelect={() => go(ROUTES.SETTINGS)}
                />
                <PaletteItem
                  icon={BookOpen}
                  label={t("apiDocs")}
                  onSelect={() => {
                    setOpen(false);
                    window.open("/docs", "_blank");
                  }}
                />
              </Group>

              <Group heading={t("settingsSection")}>
                <PaletteItem
                  icon={UserCircle}
                  label={t("profile")}
                  onSelect={() => go(ROUTES.SETTINGS_PROFILE)}
                />
                <PaletteItem
                  icon={Shield}
                  label={t("account")}
                  onSelect={() => go(ROUTES.SETTINGS_ACCOUNT)}
                />
                <PaletteItem
                  icon={Palette}
                  label={t("appearance")}
                  onSelect={() => {
                    restoreFocus.current = false;
                    setOpen(false);
                    useSettingsViewStore.getState().open("appearance", opener.current);
                  }}
                />
                <PaletteItem
                  icon={Bell}
                  label={t("notifications")}
                  onSelect={() => go(ROUTES.SETTINGS_NOTIFICATIONS)}
                />
                <PaletteItem
                  icon={Slash}
                  label={t("slashCommands")}
                  onSelect={() => go(ROUTES.SETTINGS_SLASH_COMMANDS)}
                />
              </Group>
              {isAppAdmin(user) && (
                <Group heading={t("admin")}>
                  <PaletteItem
                    icon={Star}
                    label={t("responseRatings")}
                    onSelect={() => go(ROUTES.ADMIN_RATINGS)}
                  />
                  <PaletteItem
                    icon={Activity}
                    label={t("allConversations")}
                    onSelect={() => go(ROUTES.ADMIN_CONVERSATIONS)}
                  />
                </Group>
              )}

              <Group heading={t("account")}>
                <PaletteItem
                  icon={LogOut}
                  label={t("logout")}
                  onSelect={() => closeAnd(logout)}
                />
              </Group>
            </Command.List>
          </Command>
      </DialogContent>
    </Dialog>
  );
}

function Group({ heading, children }: { heading: string; children: React.ReactNode }) {
  return (
    <Command.Group
      heading={heading}
      className="[&_[cmdk-group-heading]]:text-muted-foreground [&_[cmdk-group-heading]]:text-meta [&_[cmdk-group-heading]]:px-3 [&_[cmdk-group-heading]]:pt-2 [&_[cmdk-group-heading]]:pb-1"
    >
      {children}
    </Command.Group>
  );
}

function PaletteItem({
  icon: Icon,
  label,
  onSelect,
}: {
  icon: LucideIcon;
  label: string;
  onSelect: () => void;
}) {
  return (
    <Command.Item
      onSelect={onSelect}
      className="text-body hover:bg-accent data-[selected=true]:bg-accent data-[selected=true]:text-accent-foreground min-h-control flex cursor-pointer items-center gap-2 rounded-md px-3 py-1"
    >
      <Icon className="text-muted-foreground size-4 shrink-0" aria-hidden="true" />
      <span className="min-w-0 flex-1 wrap-anywhere">{label}</span>
    </Command.Item>
  );
}
