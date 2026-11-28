"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import { useEffect, useRef } from "react";
import { Globe } from "lucide-react";
import { useSourcesPanelStore } from "@/stores/sources-panel-store";
import { useSessionDock } from "@/components/workbench/session-dock";
import type { SourceItem } from "@/lib/chat-sources";
import { cn } from "@/lib/utils";
import { ChatDetailPanel } from "./chat-detail-panel";

function SourceRow({ item, highlighted }: { item: SourceItem; highlighted: boolean }) {
  const ui = useWorkspaceText();
  const ref = useRef<HTMLLIElement>(null);
  useEffect(() => {
    if (highlighted) ref.current?.scrollIntoView({ block: "nearest", behavior: "instant" });
  }, [highlighted]);

  return (
    <li
      ref={ref}
      aria-current={highlighted || undefined}
      className={cn(
        "bg-card rounded-card grid min-w-0 grid-cols-[auto_minmax(0,1fr)] gap-2 border p-3",
        highlighted && "border-ring bg-accent",
      )}
    >
      {item.type === "rag" ? (
        <span className="text-body text-muted-foreground tabular-nums">[{item.index}]</span>
      ) : (
        <Globe className="text-muted-foreground mt-0.5 size-4" aria-hidden="true" />
      )}
      <div className="min-w-0 space-y-1">
        <p className="text-body font-medium wrap-anywhere">
          {item.url ? (
            <a
              href={item.url}
              target="_blank"
              rel="noopener noreferrer"
              className="text-link focus-visible:outline-ring underline underline-offset-2 focus-visible:outline-2 focus-visible:outline-offset-2"
            >
              {item.title}
            </a>
          ) : (
            item.title
          )}
        </p>
        {item.subtitle && (
          <p className="text-meta text-muted-foreground wrap-anywhere">{item.subtitle}</p>
        )}
        {item.content && <p className="text-body wrap-anywhere">{item.content}</p>}
        {item.score !== undefined && (
          <p className="text-meta text-muted-foreground tabular-nums">{ui("관련도")} {item.score.toFixed(2)}
          </p>
        )}
      </div>
    </li>
  );
}

export function SourcesPanel() {
  const ui = useWorkspaceText();
  const { isOpen, sources, highlightedIndex, invoker, close } = useSourcesPanelStore();
  const { wide } = useSessionDock();
  if (!isOpen) return null;

  const groups = [
    { type: "rag", label: ui("자료") },
    { type: "web", label: ui("웹") },
  ] as const;

  return (
    <ChatDetailPanel
      invoker={invoker}
      title={ui("출처")}
      subtitle={ui("{0}개", [sources.length])}
      docked={wide}
      onClose={close}
      closeLabel={ui("출처 닫기")}
    >
      <div className="min-h-0 flex-1 space-y-4 overflow-y-auto px-3 py-3">
        {groups.map(({ type, label }) => {
          const items = sources.filter((source) => source.type === type);
          if (!items.length) return null;
          return (
            <section key={type} className="space-y-2">
              <h3 className="text-heading">{label}</h3>
              <ul className="space-y-2">
                {items.map((item, position) => (
                  <SourceRow
                    key={`${item.index}-${position}`}
                    item={item}
                    highlighted={item.index === highlightedIndex}
                  />
                ))}
              </ul>
            </section>
          );
        })}
      </div>
    </ChatDetailPanel>
  );
}
