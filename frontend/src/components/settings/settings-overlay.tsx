"use client";

import { useEffect, useId, useLayoutEffect, useRef } from "react";
import { usePathname } from "next/navigation";
import { SETTINGS_PARAM, isSettingsSection } from "@/lib/settings-sections";
import { useSettingsViewStore } from "@/stores/settings-view-store";
import { SettingsSectionBody } from "./settings-section-body";
import { SettingsView } from "./settings-view";

function syncUrl(section: string | null) {
  const url = new URL(window.location.href);
  if (section) url.searchParams.set(SETTINGS_PARAM, section);
  else url.searchParams.delete(SETTINGS_PARAM);
  if (url.href !== window.location.href) window.history.replaceState(window.history.state, "", url);
}

function restoreFocus(invoker: HTMLElement | null) {
  requestAnimationFrame(() => {
    const target = invoker?.isConnected ? invoker : document.getElementById("main");
    target?.focus({ preventScroll: true });
  });
}

/**
 * Settings over the whole window. The dashboard underneath stays mounted but inert, so a chat
 * draft and a running CLI turn survive opening settings. `?settings=<section>` opens it directly.
 */
export function SettingsOverlay() {
  const section = useSettingsViewStore((state) => state.section);
  const select = useSettingsViewStore((state) => state.select);
  const pathname = usePathname();
  const root = useRef<HTMLDivElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const titleId = useId();
  const lastPath = useRef(pathname);

  useEffect(() => {
    const requested = new URL(window.location.href).searchParams.get(SETTINGS_PARAM);
    if (isSettingsSection(requested)) useSettingsViewStore.getState().open(requested, null);
  }, []);

  useEffect(() => {
    syncUrl(section);
  }, [section]);

  useEffect(() => {
    const url = new URL(window.location.href);
    url.searchParams.delete(SETTINGS_PARAM);
    useSettingsViewStore.setState({ returnTo: url.pathname + url.search });
  }, [pathname]);

  // A route change (a link inside settings, a deep link elsewhere) closes the layer.
  useEffect(() => {
    if (lastPath.current === pathname) return;
    lastPath.current = pathname;
    if (useSettingsViewStore.getState().section) useSettingsViewStore.getState().close();
  }, [pathname]);

  const open = section !== null;
  useLayoutEffect(() => {
    const layer = root.current;
    const frame = layer?.parentElement;
    if (!open || !layer || !frame) return;
    // Remember which attributes the layer added, so closing keeps ones the frame set itself.
    const added: [HTMLElement, string][] = [];
    for (const child of Array.from(frame.children)) {
      if (child === layer || !(child instanceof HTMLElement)) continue;
      for (const [name, value] of [["inert", ""], ["aria-hidden", "true"]] as const) {
        if (child.hasAttribute(name)) continue;
        child.setAttribute(name, value);
        added.push([child, name]);
      }
    }
    return () => {
      for (const [child, name] of added) child.removeAttribute(name);
    };
  }, [open]);

  // Read before the section's own effects run: a pending focus target belongs to the section.
  useLayoutEffect(() => {
    if (!open) return;
    const focusTitle = () => heading.current?.focus({ preventScroll: true });
    if (!useSettingsViewStore.getState().focusTarget) {
      const frame = requestAnimationFrame(focusTitle);
      return () => cancelAnimationFrame(frame);
    }
    const timer = window.setTimeout(() => {
      if (!useSettingsViewStore.getState().takeFocusTarget()) return;
      const active = document.activeElement;
      if (!active || active === document.body || !root.current?.contains(active)) focusTitle();
    }, 1500);
    return () => window.clearTimeout(timer);
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (event: globalThis.KeyboardEvent) => {
      // Menus and dialogs portaled out of the layer handle their own Escape.
      if (event.key !== "Escape" || event.defaultPrevented) return;
      if (!(event.target instanceof Node) || !root.current?.contains(event.target)) return;
      event.preventDefault();
      restoreFocus(useSettingsViewStore.getState().close());
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [open]);

  if (!section) return null;
  return (
    <div ref={root} data-settings-layer role="dialog" aria-modal="true" aria-labelledby={titleId}
      className="bg-background text-body fixed inset-0 z-50 flex min-h-0 min-w-0 flex-col">
      <SettingsView ref={heading} section={section} titleId={titleId} onSelect={select}
        onClose={() => restoreFocus(useSettingsViewStore.getState().close())}>
        <SettingsSectionBody section={section} />
      </SettingsView>
    </div>
  );
}
