"use client";

import Link from "next/link";
import { useRef } from "react";
import { BrandMark } from "./brand-mark";
import { GuardedLink, useNavigationOnClose } from "./guarded-link";
import {
  Activity,
  ChevronDown,
  LayoutDashboard,
  LogOut,
  Menu,
  MessageSquare,
  Search,
  Settings,
  ShieldCheck,
  Star,
  UserCircle,
  Users,
  type LucideIcon,
} from "lucide-react";
import { useTranslations } from "next-intl";

import { AppearanceSettingsButton } from "@/components/settings/appearance-settings-button";
import {
  Avatar,
  AvatarFallback,
  AvatarImage,
  Button,
  DialogTrigger,
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui";
import { useAuth } from "@/hooks";
import { useActiveRoute } from "@/lib/active-route";
import { APP_NAME, ROUTES } from "@/lib/constants";
import { cn, isAppAdmin } from "@/lib/utils";
import { useAuthStore } from "@/stores";
import { useFilePreviewStore } from "@/stores/file-preview-store";
import { useCliRunGuardStore } from "@/stores/cli-run-guard-store";
import { useSettingsViewStore } from "@/stores/settings-view-store";

type NavLeaf = { labelKey: string; href: string; icon: LucideIcon };
type NavEntry =
  | ({ kind: "link" } & NavLeaf)
  | { kind: "menu"; labelKey: string; icon: LucideIcon; items: NavLeaf[] };

const NAV: NavEntry[] = [
  { kind: "link", labelKey: "dashboard", href: ROUTES.DASHBOARD, icon: LayoutDashboard },
  { kind: "link", labelKey: "chat", href: ROUTES.CHAT, icon: MessageSquare },
  {
    kind: "menu",
    labelKey: "admin",
    icon: ShieldCheck,
    items: [
      { labelKey: "overview", href: ROUTES.ADMIN, icon: LayoutDashboard },
      { labelKey: "users", href: ROUTES.ADMIN_USERS, icon: Users },
      { labelKey: "conversations", href: ROUTES.ADMIN_CONVERSATIONS, icon: MessageSquare },
      { labelKey: "ratings", href: ROUTES.ADMIN_RATINGS, icon: Star },
      { labelKey: "systemHealth", href: ROUTES.ADMIN_SYSTEM, icon: Activity },
    ],
  },
];

const navStyle = (active: boolean) =>
  active ? "bg-accent text-accent-foreground font-semibold" : "text-muted-foreground";

function MainNavigation({ isAdmin }: { isAdmin: boolean }) {
  const t = useTranslations("nav");
  const isActive = useActiveRoute();
  return (
    <nav aria-label={t("primary")} className="hidden min-w-0 flex-wrap items-center gap-1 lg:flex">
      {NAV.map((entry) => {
        if (entry.kind === "link") {
          const active = isActive(entry.href);
          return (
            <Button key={entry.href} variant="ghost" className={navStyle(active)} asChild>
              <GuardedLink href={entry.href} aria-current={active ? "page" : undefined}>
                <entry.icon aria-hidden="true" />
                {t(entry.labelKey)}
              </GuardedLink>
            </Button>
          );
        }
        if (!isAdmin) return null;
        const active = entry.items.some((item) => isActive(item.href));
        return (
          <DropdownMenu key={entry.labelKey}>
            <DropdownMenuTrigger asChild>
              <Button variant="ghost" className={navStyle(active)}>
                <entry.icon aria-hidden="true" />
                {t(entry.labelKey)}
                <ChevronDown aria-hidden="true" />
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="start" className="w-56">
              {entry.items.map((item) => (
                <DropdownMenuItem key={item.href} asChild>
                  <GuardedLink
                    href={item.href}
                    aria-current={isActive(item.href, true) ? "page" : undefined}
                  >
                    <item.icon aria-hidden="true" />
                    {t(item.labelKey)}
                  </GuardedLink>
                </DropdownMenuItem>
              ))}
            </DropdownMenuContent>
          </DropdownMenu>
        );
      })}
    </nav>
  );
}

export function AccountMenu({ workspace = false }: { workspace?: boolean }) {
  const { user, isAuthenticated, logout } = useAuth();
  const avatarVersion = useAuthStore((state) => state.avatarVersion);
  const t = useTranslations("nav");
  const navigationOnClose = useNavigationOnClose();
  const trigger = useRef<HTMLButtonElement>(null);
  const openSettings = useSettingsViewStore((state) => state.open);
  if (!isAuthenticated) {
    return (
      <>
        <Button variant="ghost" asChild>
          <Link href={ROUTES.LOGIN}>{t("login")}</Link>
        </Button>
        <Button asChild>
          <Link href={ROUTES.REGISTER}>{t("register")}</Link>
        </Button>
      </>
    );
  }

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button ref={trigger} type="button" variant="ghost" size={workspace ? "icon-sm" : "icon"}
          className={cn(
            "size-auto p-0.5",
            workspace ? "min-h-control-compact min-w-control-compact pointer-coarse:min-h-11 pointer-coarse:min-w-11" : "min-h-control min-w-control",
          )}
          aria-label={t("account")} title={t("account")}>
          <Avatar className="size-[2.18em] min-h-6 min-w-6 text-meta">
            {user?.avatar_url && (
              <AvatarImage src={`/api/users/avatar/${user.id}?v=${avatarVersion}`} alt="" />
            )}
            <AvatarFallback className="bg-foreground text-background text-meta font-semibold">
              {user?.email?.substring(0, 2).toUpperCase() || "U"}
            </AvatarFallback>
          </Avatar>
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent side={workspace ? "top" : undefined} align={workspace ? "start" : "end"}
        className="w-56" onCloseAutoFocus={(event) => {
        if (navigationOnClose.complete() || useSettingsViewStore.getState().section) event.preventDefault();
      }}>
        <DropdownMenuLabel className="flex flex-col">
          <span className="text-body font-semibold wrap-anywhere">
            {user?.full_name || user?.email?.split("@")[0]}
          </span>
          <span className="text-meta text-muted-foreground font-normal wrap-anywhere">
            {user?.email}
          </span>
        </DropdownMenuLabel>
        <DropdownMenuSeparator />
        {workspace && (
          <DropdownMenuItem asChild>
            <GuardedLink href={ROUTES.DASHBOARD} deferWhileRunning={navigationOnClose.defer}>
              <LayoutDashboard aria-hidden="true" />
              {t("dashboard")}
            </GuardedLink>
          </DropdownMenuItem>
        )}
        {workspace && isAppAdmin(user) && (
          <DropdownMenuItem asChild>
            <GuardedLink href={ROUTES.ADMIN} deferWhileRunning={navigationOnClose.defer}>
              <ShieldCheck aria-hidden="true" />
              {t("admin")}
            </GuardedLink>
          </DropdownMenuItem>
        )}
        <DropdownMenuItem asChild>
          <GuardedLink href={ROUTES.PROFILE} deferWhileRunning={navigationOnClose.defer}>
            <UserCircle aria-hidden="true" />
            {t("profile")}
          </GuardedLink>
        </DropdownMenuItem>
        <DropdownMenuItem onSelect={() => openSettings("runners", trigger.current)}>
          <Settings aria-hidden="true" />
          {t("settings")}
        </DropdownMenuItem>
        <DropdownMenuSeparator />
        <DropdownMenuItem
          onSelect={() => {
            const guard = useCliRunGuardStore.getState();
            if (guard.busy || useFilePreviewStore.getState().dirty) navigationOnClose.defer(() => guard.guard(logout));
            else void logout();
          }}
          className="text-status-danger focus:text-status-danger"
        >
          <LogOut aria-hidden="true" />
          {t("logout")}
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

export function Header() {
  const user = useAuthStore((state) => state.user);
  const t = useTranslations("nav");
  const isActive = useActiveRoute();

  return (
    <header className="bg-background z-40 w-full shrink-0">
      <div className="workspace-toolbar flex flex-wrap items-center justify-between gap-x-2 px-3">
        <div className="flex min-w-0 items-center gap-1 sm:gap-2">
          <DialogTrigger asChild>
            <Button variant="ghost" size="icon" className="lg:hidden" aria-label={t("toggleMenu")}
              onClick={(event) => event.currentTarget.focus({ preventScroll: true })}>
              <Menu aria-hidden="true" />
            </Button>
          </DialogTrigger>

          <Button variant="ghost" className="[&_svg]:size-5" asChild>
            <GuardedLink href={ROUTES.DASHBOARD} aria-label={APP_NAME} tabIndex={0} data-app-brand-link>
              <BrandMark />
              <span className="hidden font-semibold sm:inline">{APP_NAME}</span>
            </GuardedLink>
          </Button>

          <MainNavigation isAdmin={isAppAdmin(user)} />
        </div>

        <div className="flex shrink-0 items-center gap-1">
          <Button
            variant="ghost"
            size="icon"
            aria-label={t("search")}
            className="text-muted-foreground hidden lg:inline-flex"
            onClick={(event) =>
              window.dispatchEvent(
                new CustomEvent("command-palette:open", { detail: event.currentTarget }),
              )
            }
          >
            <Search aria-hidden="true" />
          </Button>
          {!isActive(ROUTES.SETTINGS) && <AppearanceSettingsButton />}
          <AccountMenu />
        </div>
      </div>
    </header>
  );
}
