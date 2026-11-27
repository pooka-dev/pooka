"use client";

import { useId, useMemo, useRef } from "react";
import {
  AssistantRuntimeProvider,
  ComposerPrimitive,
  MessagePrimitive,
  ThreadPrimitive,
  useAui,
  useAuiState,
  useLocalRuntime,
  type ChatModelAdapter,
} from "@assistant-ui/react";
import { ArrowDown, ArrowUp, Square } from "lucide-react";

import { Button, Label } from "@/components/ui";
import { storyMessages, type StoryLocale } from "./messages";

type ChatCopy = (typeof storyMessages)[StoryLocale]["chat"];

function waitForChunk(signal: AbortSignal) {
  return new Promise<void>((resolve) => {
    if (signal.aborted) {
      resolve();
      return;
    }
    const finish = () => {
      clearTimeout(timer);
      signal.removeEventListener("abort", finish);
      resolve();
    };
    const timer = setTimeout(finish, 625);
    signal.addEventListener("abort", finish, { once: true });
  });
}

function SampleThread({ copy }: { copy: ChatCopy }) {
  const aui = useAui();
  const input = useRef<HTMLTextAreaElement>(null);
  const viewport = useRef<HTMLDivElement>(null);
  const inputId = useId();
  const running = useAuiState((state) => state.thread.isRunning);
  const empty = useAuiState((state) => state.thread.isEmpty);
  const last = useAuiState((state) => state.thread.messages.at(-1));
  const lastStatus = last?.role === "assistant" ? last.status : undefined;
  const cancelled = lastStatus?.type === "incomplete" && lastStatus.reason === "cancelled";
  const hasPartialReply = last?.content.some((part) => part.type === "text" && part.text !== "");

  return (
    <ThreadPrimitive.Root className="ds-surface min-w-0 space-y-3">
      <header className="border-border space-y-1 border-b pb-3">
        <h3 className="ds-title wrap-break-word">{copy.room}</h3>
        <p className="ds-meta text-muted-foreground">{copy.runtime}</p>
      </header>
      <ThreadPrimitive.Viewport
        ref={viewport}
        aria-label={copy.room}
        role="region"
        tabIndex={0}
        scrollToBottomOnRunStart={false}
        className="max-h-72 min-h-40 space-y-4 overflow-y-auto px-2 py-3"
      >
        {empty && (
          <div className="space-y-2">
            <p className="ds-body text-muted-foreground">{copy.empty}</p>
            <Button
              type="button"
              variant="outline"
              className="ds-outline-action ds-control-box"
              onClick={() => {
                aui.composer.setText(copy.question);
                input.current?.focus();
              }}
            >
              {copy.insertQuestion}
            </Button>
          </div>
        )}
        <ThreadPrimitive.Messages>
          {({ message }) => (
            <MessagePrimitive.Root
              className={
                message.role === "user"
                  ? "bg-muted ml-auto w-fit max-w-[90%] rounded-[8px] px-3 py-2"
                  : "max-w-prose"
              }
            >
              <p className="ds-meta text-muted-foreground mb-1 font-medium">
                {message.role === "user" ? copy.user : copy.assistant}
              </p>
              <div className="ds-body wrap-anywhere whitespace-pre-wrap">
                <MessagePrimitive.Parts />
              </div>
            </MessagePrimitive.Root>
          )}
        </ThreadPrimitive.Messages>
      </ThreadPrimitive.Viewport>
      <ThreadPrimitive.ScrollToBottom asChild behavior="instant">
        <Button
          type="button"
          variant="ghost"
          className="ds-control-box pl-3.5 disabled:hidden"
          onClick={() => viewport.current?.focus({ preventScroll: true })}
        >
          <ArrowDown aria-hidden />
          {copy.latest}
        </Button>
      </ThreadPrimitive.ScrollToBottom>
      <p role="status" className="ds-body min-h-5">
        {running
          ? copy.running
          : cancelled
            ? hasPartialReply
              ? copy.cancelled
              : copy.stoppedBeforeResponse
            : lastStatus?.type === "complete"
              ? copy.succeeded
              : null}
      </p>
      <ComposerPrimitive.Root className="ds-control bg-background space-y-2 rounded-[12px] border p-1.5">
        <Label htmlFor={inputId} className="px-2 pt-1">
          {copy.input}
        </Label>
        <ComposerPrimitive.Input
          id={inputId}
          ref={input}
          readOnly={running}
          minRows={2}
          maxRows={4}
          placeholder={copy.placeholder}
          cancelOnEscape={false}
          addAttachmentOnPaste={false}
          unstable_focusOnScrollToBottom={false}
          className="ds-body placeholder:text-muted-foreground block w-full resize-none rounded-md bg-transparent px-2 py-1"
        />
        <div className="flex justify-end">
          {running ? (
            <ComposerPrimitive.Cancel asChild>
              <Button
                type="button"
                variant="outline"
                className="ds-outline-action ds-control-box ds-confirmation-control pl-3.5"
                onClick={() => input.current?.focus({ preventScroll: true })}
              >
                <Square aria-hidden />
                {copy.stop}
              </Button>
            </ComposerPrimitive.Cancel>
          ) : (
            <ComposerPrimitive.Send asChild>
              <Button
                type="button"
                className="ds-control-box ds-confirmation-control pl-3.5"
                onClick={() => input.current?.focus({ preventScroll: true })}
              >
                <ArrowUp aria-hidden />
                {copy.send}
              </Button>
            </ComposerPrimitive.Send>
          )}
        </div>
      </ComposerPrimitive.Root>
    </ThreadPrimitive.Root>
  );
}

export function ChatStory({ locale = "ko" }: { locale?: StoryLocale }) {
  const copy = storyMessages[locale].chat;
  const adapter = useMemo<ChatModelAdapter>(
    () => ({
      async *run({ abortSignal }) {
        let text = "";
        for (const chunk of copy.response) {
          await waitForChunk(abortSignal);
          if (abortSignal.aborted) return;
          text += chunk;
          yield { content: [{ type: "text", text }] };
        }
      },
    }),
    [copy.response],
  );
  const runtime = useLocalRuntime(adapter);
  return (
    <AssistantRuntimeProvider runtime={runtime}>
      <SampleThread copy={copy} />
    </AssistantRuntimeProvider>
  );
}
