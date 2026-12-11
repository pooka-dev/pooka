"use client";

import { useId, useLayoutEffect, useRef, useState } from "react";
import { cn } from "@/lib/utils";
import { useWorkspaceText } from "@/lib/workspace-copy";

/** Text clamped to two lines, with "더 보기 / 접기" only when it is actually longer (PD-40). */
export function CollapsibleText({ text, className }: { text: string; className?: string }) {
  const ui = useWorkspaceText();
  const id = useId();
  const ref = useRef<HTMLParagraphElement>(null);
  const [expanded, setExpanded] = useState(false);
  const [overflows, setOverflows] = useState(false);

  useLayoutEffect(() => {
    const el = ref.current;
    if (!el || expanded) return;
    const measure = () => setOverflows(el.scrollHeight > el.clientHeight + 1);
    measure();
    if (typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    return () => observer.disconnect();
  }, [text, expanded]);

  return (
    <div className="min-w-0">
      <p
        id={id}
        ref={ref}
        className={cn(className, "break-words [overflow-wrap:anywhere]", !expanded && "line-clamp-2")}
      >
        {text}
      </p>
      {(overflows || expanded) && (
        <button
          type="button"
          aria-expanded={expanded}
          aria-controls={id}
          onClick={() => setExpanded((open) => !open)}
          className="text-meta text-primary focus-visible:outline-ring mt-0.5 rounded-sm hover:underline focus-visible:outline-2"
        >
          {expanded ? ui("Show less") : ui("Show more")}
        </button>
      )}
    </div>
  );
}
