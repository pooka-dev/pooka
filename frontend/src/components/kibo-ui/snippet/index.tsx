"use client";

/**
 * Adapted from Kibo UI Snippet (MIT, see ../LICENSE): https://www.kibo-ui.com/components/snippet
 * pooka changes: the copy button stays visible for keyboard and touch, announces the result,
 * long commands scroll instead of being truncated, 8px surface radius and 12/16 code text.
 */
import { useWorkspaceText } from "@/lib/workspace-copy";
import { Check, Copy } from "lucide-react";
import type { ComponentProps, HTMLAttributes } from "react";

import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useCopyToClipboard } from "@/hooks/use-copy-to-clipboard";
import { cn } from "@/lib/utils";

export type SnippetProps = ComponentProps<typeof Tabs>;

export const Snippet = ({ className, ...props }: SnippetProps) => (
  <Tabs className={cn("bg-card w-full overflow-hidden rounded-lg border", className)} {...props} />
);

export type SnippetHeaderProps = HTMLAttributes<HTMLDivElement>;

export const SnippetHeader = ({ className, ...props }: SnippetHeaderProps) => (
  <div
    className={cn(
      "bg-muted flex flex-wrap items-center justify-between gap-2 border-b px-1 py-1",
      className,
    )}
    {...props}
  />
);

export type SnippetCopyButtonProps = Omit<ComponentProps<typeof Button>, "value"> & {
  value: string;
  /** Accessible name before copying. */
  label?: string;
  copiedLabel?: string;
};

export const SnippetCopyButton = ({
  value,
  label: initialLabel,
  copiedLabel: initialCopiedLabel,
  className,
  ...props
}: SnippetCopyButtonProps) => {
  const ui = useWorkspaceText();
  const label = initialLabel ?? ui("명령 복사");
  const copiedLabel = initialCopiedLabel ?? ui("복사됨");
  const { copy, copied } = useCopyToClipboard();

  return (
    <>
      <Button
        type="button"
        variant="ghost"
        size="icon-sm"
        aria-label={copied ? copiedLabel : label}
        className={cn("shrink-0", className)}
        onClick={() => void copy(value)}
        {...props}
      >
        {copied ? <Check aria-hidden /> : <Copy aria-hidden />}
      </Button>
      <span role="status" className="sr-only">
        {copied ? copiedLabel : ""}
      </span>
    </>
  );
};

export type SnippetTabsListProps = ComponentProps<typeof TabsList>;

/** 32px track with 28px tabs, matching the copy button row. */
export const SnippetTabsList = ({ className, ...props }: SnippetTabsListProps) => (
  <TabsList className={cn("h-auto min-h-8 flex-wrap p-0.5", className)} {...props} />
);

export type SnippetTabsTriggerProps = ComponentProps<typeof TabsTrigger>;

export const SnippetTabsTrigger = ({ className, ...props }: SnippetTabsTriggerProps) => (
  <TabsTrigger className={cn("gap-1.5", className)} {...props} />
);

export type SnippetTabsContentProps = ComponentProps<typeof TabsContent>;

export const SnippetTabsContent = ({ className, children, ...props }: SnippetTabsContentProps) => (
  <TabsContent className={cn("mt-0", className)} {...props}>
    <pre className="overflow-x-auto px-3 py-2 font-mono text-xs leading-4 whitespace-pre">
      <code>{children}</code>
    </pre>
  </TabsContent>
);
