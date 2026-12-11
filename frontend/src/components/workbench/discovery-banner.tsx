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
import {
  DiscoveryResultLine,
  discoveryResultText,
} from "@/components/workbench/discovery-result-line";
import { useWorkspaceText } from "@/lib/workspace-copy";
import { useAuthStore } from "@/stores";
import { useSettingsViewStore } from "@/stores/settings-view-store";
import { toast } from "sonner";
import type { ExtensionItem } from "@/api/extensions-catalog";
import type { WorkspaceText } from "@/lib/workspace-copy";

interface DiscoveryBannerProps {
  /** Only shown on a new empty chat when at least one runner is connected and setup guide is closed. */
  eligible: boolean;
  /** True while the composer holds text (an empty, focused composer does not pause). */
  paused: boolean;
  /** Incrementing signal from the thread when the user sends; the thread defers the shown items (F3.4). */
  dismissSignal?: number;
  /** Reports whether the card is on screen, so the thread only defers items the user actually saw. */
  onShownChange?: (shown: boolean) => void;
}

const COUNTDOWN_SECONDS = 10;

const KIND_COUNT: Record<string, [one: string, many: string]> = {
  skill: ["1 skill", "{0} skills"],
  connector: ["1 connector", "{0} connectors"],
  plugin: ["1 plugin", "{0} plugins"],
};

function kindCount(ui: WorkspaceText, kind: string, n: number) {
  const [one, many] = KIND_COUNT[kind]!;
  return n === 1 ? ui(one) : ui(many, [n]);
}

/** Names each kind found, with singular and plural forms picked here because ui() has no ICU. */
export function discoveryTitle(ui: WorkspaceText, items: readonly ExtensionItem[]) {
  const counts = (["skill", "connector", "plugin"] as const)
    .map((kind) => [kind, items.filter((item) => item.kind === kind).length] as const)
    .filter(([, n]) => n > 0);
  if (counts.length === 1) {
    const [kind, n] = counts[0]!;
    const one = {
      skill: "내 CLI에서 스킬 1개를 찾았습니다",
      connector: "내 CLI에서 연결 1개를 찾았습니다",
      plugin: "내 CLI에서 플러그인 1개를 찾았습니다",
    }[kind];
    const many = {
      skill: "내 CLI에서 스킬 {0}개를 찾았습니다",
      connector: "내 CLI에서 연결 {0}개를 찾았습니다",
      plugin: "내 CLI에서 플러그인 {0}개를 찾았습니다",
    }[kind];
    return n === 1 ? ui(one) : ui(many, [n]);
  }
  if (counts.length === 2 && !counts.some(([kind]) => kind === "plugin")) {
    return ui("내 CLI에서 {0}와 {1}를 찾았습니다", [
      kindCount(ui, "skill", counts[0]![1]),
      kindCount(ui, "connector", counts[1]![1]),
    ]);
  }
  const summary = counts.map(([kind, n]) => kindCount(ui, kind, n)).join(" · ");
  return ui("내 CLI에서 확장 {0}개를 찾았습니다 ({1})", [items.length, summary]);
}

export function DiscoveryBanner({
  eligible,
  paused,
  dismissSignal = 0,
  onShownChange,
}: DiscoveryBannerProps) {
  const ui = useWorkspaceText();
  const userId = useAuthStore((state) => state.user?.id);
  const openSettings = useSettingsViewStore((state) => state.open);
  const settingsOpen = useSettingsViewStore((state) => Boolean(state.section));
  const queryClient = useQueryClient();

  const [seconds, setSeconds] = useState(COUNTDOWN_SECONDS);
  const [hovered, setHovered] = useState(false);
  const [focused, setFocused] = useState(false);
  const [autoOff, setAutoOff] = useState(false);
  const [dialogOpen, setDialogOpen] = useState(false);
  const [closed, setClosed] = useState(false);
  const [result, setResult] = useState<{
    added: number;
    failed: number;
    userStarted: boolean;
  } | null>(null);
  const userStartedRef = useRef(false);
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

  const discovered = (catalog.data?.discovered ?? []).filter((item) => !item.failure_reason);
  const visible = eligible && !closed && discovered.length > 0;
  const isPaused = paused || hovered || focused || settingsOpen || dialogOpen || autoOff;

  const enableAllMut = useMutation({
    mutationFn: enableAllDiscovered,
    onSuccess: (res) => {
      setClosed(true);
      if ((res.failed ?? 0) > 0) {
        setResult({
          added: res.added,
          failed: res.failed ?? 0,
          userStarted: userStartedRef.current,
        });
      }
      void queryClient.invalidateQueries({ queryKey: ["workbench", userId, "extensions"] });
      void queryClient.invalidateQueries({ queryKey: ["workbench", userId, "runtime/skills"] });
    },
    onError: (err) => {
      toast.error(err instanceof Error ? ui(err.message) : ui("가져오지 못함"));
      // Back to the card's first state, without retrying on its own.
      setSeconds(COUNTDOWN_SECONDS);
      setAutoOff(true);
      firedRef.current = false;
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

  // Attach hover pause listeners cleanly via DOM ref (avoids jsx-a11y warning on <section>).
  useEffect(() => {
    const el = containerRef.current;
    if (!el) return;
    const onEnter = () => setHovered(true);
    const onLeave = () => setHovered(false);
    el.addEventListener("pointerenter", onEnter);
    el.addEventListener("pointerleave", onLeave);
    return () => {
      el.removeEventListener("pointerenter", onEnter);
      el.removeEventListener("pointerleave", onLeave);
    };
  }, [visible]);

  useEffect(() => {
    onShownChange?.(visible);
    return () => onShownChange?.(false);
  }, [visible, onShownChange]);

  // F3.4: the thread defers the shown items on send; the card only steps aside here.
  const prevSignalRef = useRef(dismissSignal);
  useEffect(() => {
    if (dismissSignal === prevSignalRef.current) return;
    prevSignalRef.current = dismissSignal;
    setResult(null);
    firedRef.current = true;
    setClosed(true);
  }, [dismissSignal]);

  // Pausing keeps the remaining seconds; the countdown resumes from there (PD-33).
  useEffect(() => {
    if (!visible || isPaused) return;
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

  const announcement = (
    <p role="status" className="sr-only">
      {result ? discoveryResultText(ui, result.added, result.failed) : ""}
    </p>
  );

  if (!visible) {
    if (!result) return announcement;
    return (
      <>
        {announcement}
        <DiscoveryResultLine
          added={result.added}
          failed={result.failed}
          focusDetails={result.userStarted}
          onDetails={(invoker) => {
            setResult(null);
            openSettings("extensions", invoker, "discovered");
          }}
          onClose={() => setResult(null)}
        />
      </>
    );
  }

  const title = discoveryTitle(ui, discovered);

  return (
    <>
      {announcement}
      <section
        ref={containerRef}
        aria-label={title}
        onFocusCapture={() => setFocused(true)}
        onBlurCapture={(e) => {
          if (!e.currentTarget.contains(e.relatedTarget as Node | null)) {
            setFocused(false);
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
            {autoOff ? "" : ui("{0}초 후 모두 연동합니다", [seconds])}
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
                userStartedRef.current = true;
                enableAllMut.mutate();
              }}
            >
              {ui("지금 연동")}
            </Button>
          </div>
        </div>
      </section>
    </>
  );
}
