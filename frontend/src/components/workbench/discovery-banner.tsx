"use client";

import { useEffect, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Sparkles } from "lucide-react";
import {
  dismissDiscovered,
  enableAllDiscovered,
  fetchExtensionsCatalog,
} from "@/api/extensions-catalog";
import { Button } from "@/components/ui/button";
import { useWorkspaceText } from "@/lib/workspace-copy";
import { useAuthStore } from "@/stores";
import { useSettingsViewStore } from "@/stores/settings-view-store";

interface DiscoveryBannerProps {
  /** Only shown on a new empty chat when at least one runner is connected and setup guide is closed. */
  eligible: boolean;
  /** True while the user is typing in the composer or an overlay makes the background inert. */
  paused: boolean;
  /** Incrementing signal from the thread to defer/dismiss the banner on send or room navigation (F3.4). */
  dismissSignal?: number;
}

const COUNTDOWN_SECONDS = 10;

export function DiscoveryBanner({ eligible, paused, dismissSignal = 0 }: DiscoveryBannerProps) {
  const ui = useWorkspaceText();
  const userId = useAuthStore((state) => state.user?.id);
  const openSettings = useSettingsViewStore((state) => state.open);
  const settingsOpen = useSettingsViewStore((state) => Boolean(state.section));
  const queryClient = useQueryClient();

  const [seconds, setSeconds] = useState(COUNTDOWN_SECONDS);
  const [hoveredOrFocused, setHoveredOrFocused] = useState(false);
  const [dialogOpen, setDialogOpen] = useState(false);
  const [closed, setClosed] = useState(false);
  const firedRef = useRef(false);
  const containerRef = useRef<HTMLElement>(null);

  useEffect(() => {
    if (typeof document === "undefined" || typeof MutationObserver === "undefined") return;
    const check = () => setDialogOpen(Boolean(document.querySelector('[role="dialog"]')));
    check();
    const obs = new MutationObserver(check);
    obs.observe(document.body, { childList: true, subtree: true });
    return () => obs.disconnect();
  }, []);

  const catalog = useQuery({
    queryKey: ["workbench", userId, "extensions"],
    enabled: eligible && !closed,
    queryFn: ({ signal }) => fetchExtensionsCatalog(signal),
    staleTime: 30_000,
    retry: false,
  });

  const discovered = catalog.data?.discovered ?? [];
  const visible = eligible && !closed && discovered.length > 0;
  const isPaused = paused || hoveredOrFocused || settingsOpen || dialogOpen;

  const enableAllMut = useMutation({
    mutationFn: enableAllDiscovered,
    onSuccess: () => {
      setClosed(true);
      void queryClient.invalidateQueries({ queryKey: ["workbench", userId, "extensions"] });
      void queryClient.invalidateQueries({ queryKey: ["workbench", userId, "runtime/skills"] });
    },
  });

  const dismissMut = useMutation({
    mutationFn: (slugs: string[]) => dismissDiscovered(slugs),
    onSuccess: () => {
      setClosed(true);
      void queryClient.invalidateQueries({ queryKey: ["workbench", userId, "extensions"] });
    },
  });

  const enableMutateRef = useRef(enableAllMut.mutate);
  enableMutateRef.current = enableAllMut.mutate;
  const dismissMutateRef = useRef(dismissMut.mutate);
  dismissMutateRef.current = dismissMut.mutate;
  const discoveredSlugsRef = useRef<string[]>([]);
  discoveredSlugsRef.current = discovered.map((d) => d.slug);

  // Attach hover pause listeners cleanly via DOM ref (avoids jsx-a11y warning on <section>).
  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    const onEnter = () => setHoveredOrFocused(true);
    const onLeave = () => setHoveredOrFocused(false);
    el.addEventListener("pointerenter", onEnter);
    el.addEventListener("pointerleave", onLeave);
    return () => {
      el.removeEventListener("pointerenter", onEnter);
      el.removeEventListener("pointerleave", onLeave);
    };
  }, [visible]);

  // F3.4: defer discovered items if user sends a message or leaves while banner is active.
  const prevSignalRef = useRef(dismissSignal);
  useEffect(() => {
    if (dismissSignal !== prevSignalRef.current) {
      prevSignalRef.current = dismissSignal;
      if (visible && !firedRef.current && discoveredSlugsRef.current.length > 0) {
        firedRef.current = true;
        dismissMutateRef.current(discoveredSlugsRef.current);
      }
    }
  }, [dismissSignal, visible]);

  // Pause & reset to 10s whenever hover/focus/typing/inert changes; interval created once (B8).
  useEffect(() => {
    if (!visible) return;
    if (isPaused) {
      setSeconds(COUNTDOWN_SECONDS);
      return;
    }
    const id = window.setInterval(() => {
      setSeconds((prev) => (prev > 0 ? prev - 1 : 0));
    }, 1000);
    return () => window.clearInterval(id);
  }, [visible, isPaused]);

  // Trigger auto-enable cleanly outside state updater when countdown reaches 0.
  useEffect(() => {
    if (visible && !isPaused && seconds === 0 && !firedRef.current) {
      firedRef.current = true;
      enableMutateRef.current();
    }
  }, [visible, isPaused, seconds]);

  if (!visible) return null;

  const skillCount = discovered.filter((d) => d.kind === "skill").length;
  const connCount = discovered.filter((d) => d.kind === "connector").length;
  const pluginCount = discovered.filter((d) => d.kind === "plugin").length;
  const otherCount = connCount + pluginCount;
  const title =
    skillCount > 0 && otherCount > 0
      ? ui("내 CLI에서 스킬 {0}개와 연결 {1}개를 찾았습니다", [skillCount, otherCount])
      : skillCount > 0
        ? ui("내 CLI에서 스킬 {0}개를 찾았습니다", [skillCount])
        : pluginCount > 0 && connCount === 0
          ? ui("내 CLI에서 플러그인 {0}개를 찾았습니다", [pluginCount])
          : ui("내 CLI에서 연결 {0}개를 찾았습니다", [otherCount]);

  return (
    <section
      ref={containerRef}
      aria-label={title}
      onFocusCapture={() => setHoveredOrFocused(true)}
      onBlurCapture={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget as Node | null)) {
          setHoveredOrFocused(false);
        }
      }}
      className="border-workspace-divider bg-card rounded-card grid gap-2 border p-3"
    >
      <div className="flex items-start gap-2">
        <Sparkles aria-hidden="true" className="text-primary mt-0.5 size-4 shrink-0" />
        <div className="min-w-0 flex-1">
          <p className="text-body font-semibold">{title}</p>
          <p className="text-meta text-muted-foreground mt-0.5">
            {ui(
              "POOKA에 연동하면 모든 실행기에서 쓸 수 있습니다. 연결은 권한에 따라 허용을 묻습니다. 원본 파일은 바꾸지 않습니다.",
            )}
          </p>
        </div>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-meta text-muted-foreground tabular-nums">
          {ui("{0}초 후 모두 연동합니다", [seconds])}
        </span>
        <div className="flex flex-wrap items-center gap-1.5">
          <Button
            type="button"
            size="compact"
            variant="ghost"
            disabled={dismissMut.isPending}
            onClick={() => {
              firedRef.current = true;
              dismissMut.mutate(discovered.map((d) => d.slug));
            }}
          >
            {ui("나중에")}
          </Button>
          <Button
            type="button"
            size="compact"
            variant="outline"
            onClick={(e) => {
              setClosed(true);
              openSettings("extensions", e.currentTarget);
            }}
          >
            {ui("자세히")}
          </Button>
          <Button
            type="button"
            size="compact"
            disabled={enableAllMut.isPending}
            onClick={() => {
              firedRef.current = true;
              enableAllMut.mutate();
            }}
          >
            {ui("지금 연동")}
          </Button>
        </div>
      </div>
    </section>
  );
}
