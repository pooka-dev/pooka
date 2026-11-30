"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import type { MouseEventHandler } from "react";
import { cn } from "@/lib/utils";
import { Button } from "@/components/ui/button";
import type { ChatMessage, ChatMessageFile } from "@/types";
import { ToolCallCard } from "./tool-call-card";
import { A2uiSurfaces } from "@/components/a2ui";
import { uiFromToolCall } from "@/lib/a2ui-protocol";
import { MarkdownContent, type MarkdownContentProps } from "./markdown-content";
import { CopyButton } from "./copy-button";
import { RatingButtons } from "./rating-buttons";
import { useChatStore, useFilePreviewStore } from "@/stores";
import { useSourcesPanelStore } from "@/stores/sources-panel-store";
import { Bot, CalendarClock, FileText, Globe, Paperclip, RefreshCw, User } from "lucide-react";
import Image from "next/image";
import { useAuthStore } from "@/stores";
import { getFileUrl } from "@/lib/file-api";
import { extractSources } from "@/lib/chat-sources";
import type { SourceItem } from "@/lib/chat-sources";

function ThinkingBlock({
  text,
  open,
  isStreaming,
}: {
  text: string;
  open: boolean;
  isStreaming: boolean;
}) {
  const ui = useWorkspaceText();
  return (
    <details
      className="border-foreground/10 bg-muted/40 group rounded-lg border px-3 py-2"
      open={open}
    >
      <summary className="text-foreground/55 hover:text-foreground/80 flex cursor-pointer items-center gap-2 font-mono text-[10px] tracking-wider uppercase select-none">
        <span className="bg-foreground/30 inline-block h-1.5 w-1.5 rounded-full" />
        {ui("Thinking")}
        {isStreaming && (
          <span className="bg-foreground/40 inline-block h-1 w-1 animate-pulse rounded-full" />
        )}
      </summary>
      <pre className="text-foreground/65 mt-2 max-h-72 overflow-y-auto font-mono text-[11px] leading-relaxed whitespace-pre-wrap">
        {text}
      </pre>
    </details>
  );
}

function TextBubble({
  text,
  showCursor,
  isUser,
  onCiteClick,
}: {
  text: string;
  showCursor: boolean;
  isUser: boolean;
  onCiteClick?: MarkdownContentProps["onCiteClick"];
}) {
  return (
    <div
      className={cn(
        "text-chat-content relative min-w-0",
        isUser ? "bg-muted rounded-card px-3 py-2" : "max-w-prose",
      )}
    >
      {isUser ? (
        <p className="wrap-anywhere whitespace-pre-wrap">{text}</p>
      ) : (
        <div className="max-w-none min-w-0">
          <MarkdownContent content={text} onCiteClick={onCiteClick} />
          {showCursor && (
            <span className="ml-1 inline-block h-4 w-1.5 animate-pulse rounded-full bg-current" />
          )}
        </div>
      )}
    </div>
  );
}

function ScheduledPost({ text }: { text: string }) {
  const ui = useWorkspaceText();
  const separator = text.indexOf("\n\n");
  if (separator < 0) return <p className="text-chat-content wrap-anywhere whitespace-pre-wrap">{text}</p>;
  const title = text.slice(0, separator);
  const body = text.slice(separator + 2);
  const lines = body.split("\n");
  return (
    <div className="text-chat-content max-w-prose space-y-1 wrap-anywhere">
      <p className="font-medium whitespace-pre-wrap">{title}</p>
      {lines.every((line) => line.startsWith("• ")) ? (
        <ul aria-label={ui("예약 게시 항목")} className="list-disc space-y-1 pl-5">
          {lines.map((line, index) => (
            <li key={index}>{line.slice(2)}</li>
          ))}
        </ul>
      ) : (
        <p className="whitespace-pre-wrap">{body}</p>
      )}
    </div>
  );
}

function SourcesButton({
  sources,
  onClick,
}: {
  sources: SourceItem[];
  onClick: MouseEventHandler<HTMLButtonElement>;
}) {
  const ui = useWorkspaceText();
  const ragCount = sources.filter((s) => s.type === "rag").length;
  const webCount = sources.filter((s) => s.type === "web").length;

  return (
    <Button type="button" onClick={onClick} variant="outline" size="compact">
      <span className="flex -space-x-1">
        {ragCount > 0 && (
          <span className="bg-muted border-background inline-flex h-4 w-4 items-center justify-center rounded-full border">
            <FileText className="text-foreground/60 h-2.5 w-2.5" />
          </span>
        )}
        {webCount > 0 && (
          <span className="bg-muted border-background inline-flex h-4 w-4 items-center justify-center rounded-full border">
            <Globe className="text-foreground/60 h-2.5 w-2.5" />
          </span>
        )}
      </span>
      <span className="text-meta">{ui("출처 {0}개", [sources.length])}</span>
    </Button>
  );
}

interface MessageItemProps {
  message: ChatMessage;
  groupPosition?: "first" | "middle" | "last" | "single";
  onRegenerate?: () => void;
}

export function MessageItem({ message, groupPosition, onRegenerate }: MessageItemProps) {
  const ui = useWorkspaceText();
  const isUser = message.role === "user";
  const scheduled = message.origin === "local-schedule";
  const updateMessage = useChatStore((state) => state.updateMessage);
  const openPreview = (file: ChatMessageFile, invoker: HTMLButtonElement) => {
    useFilePreviewStore.getState().guard(() => {
      useSourcesPanelStore.getState().close();
      useFilePreviewStore.getState().open(file, invoker);
    });
  };
  const openSources = (items: SourceItem[], index: number | null, invoker: HTMLButtonElement) => {
    useFilePreviewStore.getState().guard(() => {
      useFilePreviewStore.getState().reset();
      useSourcesPanelStore.getState().open(items, index, invoker);
    });
  };
  const { user: authUser, avatarVersion } = useAuthStore();
  const isGrouped = groupPosition && groupPosition !== "single";

  const sources = !isUser ? extractSources(message) : [];
  const hasSources = sources.length > 0 && !message.isStreaming;
  const onCiteClick: MarkdownContentProps["onCiteClick"] = hasSources
    ? (index, invoker) => openSources(sources, index, invoker)
    : undefined;

  return (
    <div
      className={cn(
        "group relative flex min-w-0 gap-2 overflow-visible sm:gap-4",
        isGrouped ? "py-2 sm:py-3" : "py-3 sm:py-4",
        isUser && "flex-row-reverse",
      )}
    >
      <span className="sr-only">{isUser ? ui("나") : scheduled ? ui("POOKA 예약") : ui("에이전트")}</span>
      {isGrouped && !isUser && (
        <div
          className="bg-border absolute left-[15px] w-0.5 sm:left-[17px]"
          style={
            groupPosition === "first"
              ? { top: "24px", bottom: "0" }
              : groupPosition === "last"
                ? { top: "0", height: "24px" }
                : { top: "0", bottom: "0" }
          }
        />
      )}
      <div
        className={cn(
          "z-10 flex h-8 w-8 flex-shrink-0 items-center justify-center overflow-hidden rounded-full sm:h-9 sm:w-9",
          isUser ? "bg-foreground text-background" : "bg-muted text-foreground",
          isGrouped && !isUser && "ring-background ring-2",
        )}
      >
        {isUser && authUser?.avatar_url ? (
          <Image
            src={`/api/users/avatar/${authUser.id}?v=${avatarVersion}`}
            alt=""
            width={36}
            height={36}
            className="h-full w-full object-cover"
            unoptimized
          />
        ) : isUser ? (
          <User className="h-4 w-4" />
        ) : scheduled ? (
          <CalendarClock aria-hidden className="h-4 w-4 sm:h-5 sm:w-5" />
        ) : (
          <Bot className="h-4 w-4 sm:h-5 sm:w-5" />
        )}
      </div>
      <div
        className={cn(
          "max-w-[88%] min-w-0 flex-1 space-y-2 sm:max-w-[85%]",
          isUser && "flex flex-col items-end",
        )}
      >
        {isUser &&
          (() => {
            const attachments: AttachmentDisplay[] =
              message.files && message.files.length > 0
                ? message.files.map((f) => ({ kind: kindFor(f), file: f }))
                : (message.fileIds ?? []).map((id) => ({ kind: "unknown" as const, id }));
            if (attachments.length === 0) return null;
            return (
              <div className="flex max-w-full flex-wrap gap-2">
                {attachments.map((att) =>
                  att.kind === "image" ? (
                    <button
                      type="button"
                      key={att.file.id}
                      onClick={(event) => openPreview(att.file, event.currentTarget)}
                      className="focus-visible:outline-ring hover:border-input rounded-card block max-w-full overflow-hidden border focus-visible:outline-2 focus-visible:outline-offset-2"
                      title={`Open ${att.file.filename}`}
                    >
                      <Image
                        src={getFileUrl(att.file.id)}
                        alt={att.file.filename}
                        width={320}
                        height={256}
                        className="h-auto max-h-64 w-auto max-w-full object-contain"
                        unoptimized
                      />
                    </button>
                  ) : "file" in att ? (
                    <FileChip
                      key={att.file.id}
                      filename={att.file.filename}
                      hint={att.file.mime_type}
                      onClick={(event) => openPreview(att.file, event.currentTarget)}
                    />
                  ) : (
                    <FileChip key={att.id} filename="Attached file" href={getFileUrl(att.id)} />
                  ),
                )}
              </div>
            );
          })()}

        {(() => {
          if (scheduled) return <ScheduledPost text={message.content} />;
          const rawParts = message.parts ?? [];
          const parts = rawParts;
          const useParts = !isUser && parts.length > 0;

          // "Thinking…" placeholder — shown until anything streams in.
          const showPlaceholder =
            !isUser &&
            message.isStreaming &&
            !message.content &&
            parts.length === 0 &&
            (!message.toolCalls || message.toolCalls.length === 0);

          return (
            <>
              {showPlaceholder && (
                <div
                  className="bg-muted flex items-center gap-2 rounded-lg px-3 py-2"
                  role="status"
                  aria-live="polite"
                >
                  <div className="flex gap-1" aria-hidden="true">
                    <span className="bg-muted-foreground/40 h-1.5 w-1.5 animate-bounce rounded-full [animation-delay:0ms]" />
                    <span className="bg-muted-foreground/40 h-1.5 w-1.5 animate-bounce rounded-full [animation-delay:150ms]" />
                    <span className="bg-muted-foreground/40 h-1.5 w-1.5 animate-bounce rounded-full [animation-delay:300ms]" />
                  </div>
                  <span className="text-muted-foreground text-xs">{ui("Thinking...")}</span>
                </div>
              )}

              {useParts ? (
                /* Ordered timeline: render each part in arrival order. */
                parts.map((part, i) => {
                  if (part.type === "thinking" && part.content) {
                    return (
                      <ThinkingBlock
                        key={part.id}
                        text={part.content}
                        open={Boolean(message.isStreaming) && i === parts.length - 1}
                        isStreaming={Boolean(message.isStreaming)}
                      />
                    );
                  }
                  if (part.type === "tool" && part.toolCall) {
                    // Tools that answer with A2UI (show_ui, show_document, diagram) render as
                    // native UI instead of a collapsed tool card.
                    const ui =
                      part.toolCall.status === "completed"
                        ? uiFromToolCall(part.toolCall.name, part.toolCall.result)
                        : null;
                    if (ui) {
                      return (
                        <div key={part.id} className="w-full">
                          <A2uiSurfaces messages={ui.messages} />
                        </div>
                      );
                    }
                    return (
                      <div key={part.id} className="w-full">
                        <ToolCallCard toolCall={part.toolCall} />
                      </div>
                    );
                  }
                  if (part.type === "text" && part.content) {
                    return (
                      <TextBubble
                        key={part.id}
                        text={part.content}
                        showCursor={Boolean(message.isStreaming) && i === parts.length - 1}
                        isUser={isUser}
                        onCiteClick={onCiteClick}
                      />
                    );
                  }
                  return null;
                })
              ) : (
                /* Legacy fallback: user / pre-parts messages. */
                <>
                  {!isUser && message.thinking && (
                    <ThinkingBlock
                      text={message.thinking}
                      open={Boolean(message.isStreaming)}
                      isStreaming={Boolean(message.isStreaming)}
                    />
                  )}
                  {message.content && (
                    <TextBubble
                      text={message.content}
                      showCursor={!isUser && Boolean(message.isStreaming)}
                      isUser={isUser}
                      onCiteClick={onCiteClick}
                    />
                  )}
                  {message.toolCalls && message.toolCalls.length > 0 && (
                    <div className="w-full space-y-2">
                      {message.toolCalls.map((toolCall) => {
                        const ui =
                          toolCall.status === "completed"
                            ? uiFromToolCall(toolCall.name, toolCall.result)
                            : null;
                        return ui ? (
                          <A2uiSurfaces key={toolCall.id} messages={ui.messages} />
                        ) : (
                          <ToolCallCard key={toolCall.id} toolCall={toolCall} />
                        );
                      })}
                    </div>
                  )}
                </>
              )}
            </>
          );
        })()}

        {hasSources && !isUser && (
          <div className="mt-1">
            <SourcesButton
              sources={sources}
              onClick={(event) => openSources(sources, null, event.currentTarget)}
            />
          </div>
        )}

        {!message.isStreaming && message.content && (
          <div className={cn("flex items-center gap-2", isUser && "flex-row-reverse")}>
            {message.timestamp && (
              <span className="text-muted-foreground text-[10px]">
                {new Date(message.timestamp).toLocaleTimeString(ui.locale, {
                  hour: "2-digit",
                  minute: "2-digit",
                })}
              </span>
            )}
            <CopyButton
              text={message.content}
              className={cn(
                "h-6 w-6 rounded-md sm:opacity-0 sm:group-hover:opacity-100",
                isUser ? "bg-secondary hover:bg-secondary/80" : "bg-muted hover:bg-muted/80",
              )}
            />
            {!isUser && !scheduled && onRegenerate && (
              <button
                type="button"
                onClick={onRegenerate}
                title={ui("Regenerate response")}
                aria-label={ui("Regenerate response")}
                className="bg-muted hover:bg-muted/80 text-foreground/70 hover:text-foreground inline-flex h-6 w-6 items-center justify-center rounded-md transition-colors sm:opacity-0 sm:group-hover:opacity-100"
              >
                <RefreshCw className="h-3 w-3" />
              </button>
            )}
            {!isUser && !scheduled && (
              <RatingButtons
                messageId={message.id}
                conversationId={message.conversationId ?? ""}
                currentRating={message.user_rating ?? null}
                ratingCount={message.rating_count ?? undefined}
                isAssistant={!isUser}
                onRatingChange={(updatedData) => {
                  updateMessage(message.id, (msg) => ({
                    ...msg,
                    user_rating: updatedData.rating,
                    rating_count: updatedData.rating_count,
                  }));
                }}
              />
            )}
          </div>
        )}
      </div>
    </div>
  );
}

type AttachmentDisplay =
  | { kind: "image"; file: ChatMessageFile }
  | { kind: "file"; file: ChatMessageFile }
  | { kind: "unknown"; id: string };

function kindFor(file: ChatMessageFile): "image" | "file" {
  if (file.file_type === "image") return "image";
  if (file.mime_type.startsWith("image/")) return "image";
  return "file";
}

function FileChip({
  filename,
  hint,
  onClick,
  href,
}: {
  filename: string;
  hint?: string;
  /** When provided, clicking opens the file in the preview panel. */
  onClick?: MouseEventHandler<HTMLButtonElement>;
  /** Fallback for legacy attachments without full metadata — opens in new tab. */
  href?: string;
}) {
  const ext = filename.includes(".") ? filename.split(".").pop()!.toLowerCase() : null;
  const className =
    "border-foreground/15 bg-card hover:border-foreground/40 inline-flex max-w-xs items-center gap-2 rounded-lg border px-3 py-2 text-left";
  const inner = (
    <>
      <span className="bg-foreground/8 text-foreground/65 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg">
        <FileText className="h-4 w-4" />
      </span>
      <span className="min-w-0 flex-1">
        <span className="text-foreground block truncate text-sm font-medium">{filename}</span>
        {ext && (
          <span className="text-foreground/55 font-mono text-[10px] tracking-wider uppercase">
            {ext}
          </span>
        )}
      </span>
      <Paperclip className="text-foreground/40 h-3.5 w-3.5 shrink-0" />
    </>
  );
  if (onClick) {
    return (
      <button type="button" onClick={onClick} className={className} title={hint ?? filename}>
        {inner}
      </button>
    );
  }
  return (
    <a
      href={href ?? "#"}
      target="_blank"
      rel="noopener noreferrer"
      className={className}
      title={hint ?? filename}
    >
      {inner}
    </a>
  );
}
