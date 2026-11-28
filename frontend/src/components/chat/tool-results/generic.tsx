"use client";
import { useWorkspaceText } from "@/lib/workspace-copy";
import type { ToolCall } from "@/types";
import { CopyButton } from "../copy-button";

function formatArgs(args: unknown): string {
  if (args === null || args === undefined) return "";
  if (typeof args === "string") {
    try {
      const parsed = JSON.parse(args);
      return JSON.stringify(parsed, null, 2);
    } catch {
      return args;
    }
  }
  return JSON.stringify(args, null, 2);
}

function isEmptyArgs(args: unknown): boolean {
  if (args === null || args === undefined) return true;
  if (typeof args === "string") {
    const text = args.trim();
    return text === "" || text === "{}";
  }
  return typeof args === "object" && Object.keys(args).length === 0;
}

function ToolArguments({ args, showEmpty = false }: { args: unknown; showEmpty?: boolean }) {
  const ui = useWorkspaceText();
  if (isEmptyArgs(args)) {
    return showEmpty ? (
      <p className="text-muted-foreground text-xs italic">{ui("No arguments")}</p>
    ) : null;
  }

  const text = formatArgs(args);
  return (
    <div className="group relative">
      <div className="mb-1 flex items-center justify-between">
        <p className="text-foreground/55 font-mono text-[10px] tracking-wider uppercase">
          {ui("Arguments")}
        </p>
        <CopyButton text={text} className="opacity-0 group-hover:opacity-100" />
      </div>
      <pre className="border-foreground/10 bg-background/60 scrollbar-thin overflow-x-auto rounded-lg border p-2.5 font-mono text-[11px] leading-relaxed">
        {text}
      </pre>
    </div>
  );
}

export function RawToolView({ toolCall, resultText }: { toolCall: ToolCall; resultText: string }) {
  const ui = useWorkspaceText();
  return (
    <div className="space-y-3">
      <ToolArguments args={toolCall.args} showEmpty />
      {toolCall.result !== undefined && resultText !== "" && (
        <div className="group relative">
          <div className="mb-1 flex items-center justify-between">
            <p className="text-foreground/55 font-mono text-[10px] tracking-wider uppercase">
              {ui("Result")}
            </p>
            <CopyButton text={resultText} className="opacity-0 group-hover:opacity-100" />
          </div>
          <pre className="border-foreground/10 bg-background/60 max-h-72 scrollbar-thin overflow-x-auto overflow-y-auto rounded-lg border p-2.5 font-mono text-[11px] leading-relaxed break-words whitespace-pre-wrap">
            {resultText}
          </pre>
        </div>
      )}
    </div>
  );
}

function formatResultObject(result: string): string | null {
  if (!result) return null;
  try {
    const parsed = JSON.parse(result);
    return parsed && typeof parsed === "object" ? JSON.stringify(parsed, null, 2) : null;
  } catch {
    return null;
  }
}

export function GenericToolResult({
  toolCall,
  resultText,
}: {
  toolCall: ToolCall;
  resultText: string;
}) {
  if (toolCall.status !== "completed" && !resultText) {
    return (
      <p className="text-muted-foreground py-2 text-xs italic">
        {toolCall.status === "error" ? "Tool failed." : "Running…"}
      </p>
    );
  }

  const prettyJson = formatResultObject(resultText);
  return (
    <div className="space-y-3 py-1">
      <ToolArguments args={toolCall.args} />
      {resultText &&
        (prettyJson ? (
          <pre className="border-foreground/10 bg-background/60 max-h-80 scrollbar-thin overflow-x-auto overflow-y-auto rounded-lg border p-2.5 font-mono text-[11px] leading-relaxed">
            {prettyJson}
          </pre>
        ) : (
          <p className="text-foreground/80 max-h-80 overflow-y-auto text-[13px] leading-relaxed break-words whitespace-pre-wrap">
            {resultText}
          </p>
        ))}
    </div>
  );
}
