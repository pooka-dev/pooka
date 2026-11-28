"use client";

import { GuardedLink } from "./guarded-link";
import { useRouter } from "next/navigation";
import { LayoutDashboard, MessageSquare, Search, Settings } from "lucide-react";
import { useTranslations } from "next-intl";

import { useActiveRoute } from "@/lib/active-route";
import { ROUTES } from "@/lib/constants";
import { cn, isAppAdmin } from "@/lib/utils";
import { useAuthStore } from "@/stores";

const actionClass =
  "text-meta min-h-control hover:bg-accent hover:text-accent-foreground focus-visible:outline-ring flex min-w-0 flex-1 flex-col items-center justify-center gap-1 rounded-md px-1 py-1.5 text-center font-medium wrap-anywhere focus-visible:-outline-offset-2 [&_svg]:size-4 [&_svg]:shrink-0";

export function MobileTabBar() {
  const user = useAuthStore((state) => state.user);
  const router = useRouter();
  const isActive = useActiveRoute();
  const t = useTranslations("nav");

  const links = [
    { label: t("chat"), href: ROUTES.CHAT, icon: MessageSquare },
    ...(isAppAdmin(user)
      ? [{ label: t("home"), href: ROUTES.DASHBOARD, icon: LayoutDashboard }]
      : []),
    { label: t("settings"), href: ROUTES.SETTINGS, icon: Settings },
  ];

  return (
    <nav
      aria-label={t("quickNavigation")}
      className="bg-background flex shrink-0 gap-1 border-t px-2 pt-1 pb-[max(0.25rem,env(safe-area-inset-bottom))] lg:hidden"
    >
      {links.map(({ label, href, icon: Icon }) => {
        const active = isActive(href);
        return (
          <GuardedLink
            key={href}
            href={href}
            aria-current={active ? "page" : undefined}
            onClick={(event) => {
              if (!isActive(href, true)) return;
              if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
              event.preventDefault();
              router.refresh();
            }}
            className={cn(
              actionClass,
              active ? "bg-accent text-accent-foreground font-semibold" : "text-muted-foreground",
            )}
          >
            <Icon aria-hidden="true" />
            <span>{label}</span>
          </GuardedLink>
        );
      })}
      <button
        type="button"
        className={cn(actionClass, "text-muted-foreground")}
        onClick={(event) =>
          window.dispatchEvent(
            new CustomEvent("command-palette:open", { detail: event.currentTarget }),
          )
        }
      >
        <Search aria-hidden="true" />
        <span>{t("search")}</span>
      </button>
    </nav>
  );
}
