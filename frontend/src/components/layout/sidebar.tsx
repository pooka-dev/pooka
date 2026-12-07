"use client";

import { useRef } from "react";
import { GuardedLink, useNavigationOnClose } from "./guarded-link";
import * as Dialog from "@radix-ui/react-dialog";
import { LayoutDashboard, MessageSquare, ShieldCheck, UserCircle, X } from "lucide-react";
import { useTranslations } from "next-intl";

import { Button } from "@/components/ui";
import { DialogOverlay } from "@/components/ui/dialog";
import { useActiveRoute } from "@/lib/active-route";
import { APP_NAME, ROUTES } from "@/lib/constants";
import { cn, isAppAdmin } from "@/lib/utils";
import { useAuthStore, useSidebarStore } from "@/stores";

const navigation = [
  { nameKey: "dashboard", href: ROUTES.DASHBOARD, icon: LayoutDashboard },
  { nameKey: "chat", href: ROUTES.CHAT, icon: MessageSquare },
  { nameKey: "profile", href: ROUTES.PROFILE, icon: UserCircle },
  { nameKey: "admin", href: ROUTES.ADMIN, icon: ShieldCheck, adminOnly: true },
] as const;

export function Sidebar({ children }: { children: React.ReactNode }) {
  const { isOpen, open, close } = useSidebarStore();
  const user = useAuthStore((state) => state.user);
  const isActive = useActiveRoute();
  const t = useTranslations("nav");
  const opener = useRef<HTMLElement | null>(null);
  const navigationOnClose = useNavigationOnClose();

  return (
    <Dialog.Root open={isOpen} onOpenChange={(next) => (next ? open() : close())}>
      {children}
      <Dialog.Portal>
        <DialogOverlay />
        <Dialog.Content
          aria-describedby={undefined}
          className="bg-background text-body fixed inset-y-0 left-0 z-50 flex w-56 max-w-full flex-col border-r"
          onOpenAutoFocus={() => {
            const active = document.activeElement;
            opener.current = active instanceof HTMLElement ? active : null;
          }}
          onCloseAutoFocus={(event) => {
            event.preventDefault();
            if (navigationOnClose.complete()) return;
            const trigger = opener.current;
            if (trigger?.isConnected && trigger.getClientRects().length > 0) {
              trigger.focus({ preventScroll: true });
              if (document.activeElement === trigger) return;
            }
            document.querySelector<HTMLElement>("[data-app-brand-link]")?.focus({ preventScroll: true });
          }}
        >
          <div className="min-h-bar flex shrink-0 items-center justify-between gap-2 border-b px-3">
            <Dialog.Title className="text-heading">{APP_NAME}</Dialog.Title>
            <Dialog.Close asChild>
              <Button variant="ghost" size="icon-sm" aria-label={t("closeMenu")}>
                <X aria-hidden="true" />
              </Button>
            </Dialog.Close>
          </div>
          <nav aria-label={t("primary")} className="min-h-0 flex-1 space-y-1 overflow-y-auto p-3">
            {navigation.map(({ nameKey, href, icon: Icon, ...item }) => {
              if ("adminOnly" in item && !isAppAdmin(user)) return null;
              const active = isActive(href);
              return (
                <Button
                  key={href}
                  variant="ghost"
                  className={cn(
                    "w-full justify-start text-left",
                    active && "bg-accent text-accent-foreground font-semibold",
                  )}
                  asChild
                >
                  <GuardedLink href={href} onClick={close} deferWhileRunning={navigationOnClose.defer}
                    aria-current={active ? "page" : undefined}>
                    <Icon aria-hidden="true" />
                    {t(nameKey)}
                  </GuardedLink>
                </Button>
              );
            })}
          </nav>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
