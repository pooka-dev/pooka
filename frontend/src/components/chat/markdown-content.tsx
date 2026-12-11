"use client";

import dynamic from "next/dynamic";
import type { PseudonymEntry } from "@/api/extensions";

export interface MarkdownContentProps {
  content: string;
  onCiteClick?: (index: number, invoker: HTMLButtonElement) => void;
  /** Restored original values to mark with the pseudonym sent to the AI (PD-20). */
  pseudonyms?: { entries: readonly PseudonymEntry[]; enabled: boolean };
}

/**
 * Public markdown renderer. The heavy markdown stack (react-markdown +
 * remark-gfm + rehype-highlight) is split into `markdown-content.impl.tsx` and
 * loaded on demand via `next/dynamic`, keeping it out of the initial bundle of
 * pages that never render chat markdown. The prop API is unchanged, so callers
 * (message rendering, file preview) need no changes.
 *
 * `ssr: false` is safe here — chat content is client-rendered and streamed in.
 * The fallback mirrors the streamed text so progressive rendering still shows
 * content immediately while the renderer chunk loads, then swaps to the rich
 * markdown output once ready.
 */
const MarkdownContentImpl = dynamic(
  () => import("./markdown-content.impl").then((m) => m.MarkdownContent),
  {
    ssr: false,
    loading: () => <p className="text-foreground/55 leading-relaxed whitespace-pre-wrap">&nbsp;</p>,
  },
);

export function MarkdownContent({ content, onCiteClick, pseudonyms }: MarkdownContentProps) {
  return <MarkdownContentImpl content={content} onCiteClick={onCiteClick} pseudonyms={pseudonyms} />;
}
