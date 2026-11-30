"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useRef } from "react";
import type { ComponentProps } from "react";

import { useCliRunGuardStore } from "@/stores/cli-run-guard-store";
import { useFilePreviewStore } from "@/stores/file-preview-store";

export function useNavigationOnClose() {
  const deferred = useRef<(() => void) | null>(null);
  return {
    defer(action: () => void) {
      deferred.current = action;
    },
    complete() {
      const action = deferred.current;
      deferred.current = null;
      if (action) queueMicrotask(action);
      return !!action;
    },
  };
}

export function GuardedLink({
  href,
  deferWhileRunning,
  ...props
}: Omit<ComponentProps<typeof Link>, "href" | "onNavigate"> & {
  href: string;
  deferWhileRunning?: (action: () => void) => void;
}) {
  const router = useRouter();
  return (
    <Link
      {...props}
      href={href}
      onNavigate={(event) => {
        const guard = useCliRunGuardStore.getState();
        if (!guard.busy && !useFilePreviewStore.getState().dirty) return;
        event.preventDefault();
        const proceed = () => guard.guard(() => router.push(href));
        if (deferWhileRunning) deferWhileRunning(proceed);
        else requestAnimationFrame(proceed);
      }}
    />
  );
}
