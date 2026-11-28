"use client";

import Link from "next/link";
import { Bell, Cpu, Palette, Shield, Slash, UserCircle } from "lucide-react";
import { useTranslations } from "next-intl";

import { Button } from "@/components/ui";
import { useActiveRoute } from "@/lib/active-route";
import { ROUTES } from "@/lib/constants";

const tabs = [
  { label: "appearance", href: ROUTES.SETTINGS_APPEARANCE, Icon: Palette },
  { label: "runtime", href: ROUTES.SETTINGS_RUNTIME, Icon: Cpu },
  { label: "profile", href: ROUTES.SETTINGS_PROFILE, Icon: UserCircle },
  { label: "account", href: ROUTES.SETTINGS_ACCOUNT, Icon: Shield },
  { label: "slashCommands", href: ROUTES.SETTINGS_SLASH_COMMANDS, Icon: Slash },
  { label: "notifications", href: ROUTES.SETTINGS_NOTIFICATIONS, Icon: Bell },
] as const;

export function SettingsNav() {
  const isActive = useActiveRoute();
  const t = useTranslations("nav");

  return (
    <nav
      aria-label={t("settings")}
      className="flex min-w-0 flex-wrap items-center gap-1 border-b pb-2"
    >
      {tabs.map(({ label, href, Icon }) => {
        const active = isActive(href);
        return (
          <Button
            key={href}
            variant={active ? "secondary" : "ghost"}
            className={active ? "font-semibold" : "text-muted-foreground"}
            asChild
          >
            <Link href={href} aria-current={active ? "page" : undefined}>
              <Icon aria-hidden="true" />
              {t(label)}
            </Link>
          </Button>
        );
      })}
    </nav>
  );
}
