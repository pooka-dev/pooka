"use client";

import { FileText, Globe, LoaderCircle, Paperclip, RotateCw, TriangleAlert, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";

import { Button } from "@/components/ui/button";
import { uploadFile } from "@/lib/file-api";
import { useWorkspaceText } from "@/lib/workspace-copy";

export const MAX_ATTACHMENTS = 10;
const MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024;
/** The longest draft the send review can mask in one go. */
const MAX_ATTACHMENT_CHARS = 32_000;

type Attachment = {
  id: string;
  fileId?: string;
  kind: "file" | "web";
  name: string;
  url?: string;
  status: "uploading" | "ready" | "waiting" | "error";
  text?: string;
  error?: string;
  errorArgs?: string[];
  truncated?: boolean;
};

export type WebSourceResult = {
  status: "COLLECTED" | "WAITING_AUTH" | "WAITING_CAPTCHA" | "BROWSER_MISSING" | "CHROME_MISSING" | "INCOMPLETE" | "BROWSER_ERROR";
  url: string;
  browser: "ego-lite" | "chrome";
  text?: string | null;
  truncated?: boolean;
  reason?: "timeout" | "browser_unreachable" | "no_profile" | "browser_start" | "browser_prompt" | null;
};
export type ReadPage = (url: string) => Promise<WebSourceResult>;

const URL_PATTERN = /https?:\/\/[^\s<>"'`)\]]+/gu;

/** Addresses in the draft that could be read on this device, in order and without repeats. */
export function draftUrls(text: string) {
  return [...new Set([...text.matchAll(URL_PATTERN)].map(([url]) => url.replace(/[.,;:!?]+$/u, "")))];
}

const browserName = (browser: WebSourceResult["browser"]) => (browser === "chrome" ? "Chrome" : "ego lite");

function webOutcome(result: WebSourceResult): Partial<Attachment> {
  const browser = browserName(result.browser);
  switch (result.status) {
    case "COLLECTED":
      return result.text?.trim()
        ? { status: "ready", text: result.text.trim(), truncated: result.truncated }
        : { status: "error", error: "페이지에서 읽을 내용을 찾지 못했습니다." };
    case "WAITING_AUTH":
      return { status: "waiting", error: "로그인 필요 · {0} 창에서 로그인한 뒤 다시 읽으세요.", errorArgs: [browser] };
    case "WAITING_CAPTCHA":
      return { status: "waiting", error: "보안 확인 필요 · {0} 창에서 확인한 뒤 다시 읽으세요.", errorArgs: [browser] };
    case "BROWSER_MISSING":
      return { status: "error", error: "ego lite가 설치되어 있지 않습니다. 설정 → 실행 환경에서 브라우저를 확인하세요." };
    case "CHROME_MISSING":
      return { status: "error", error: "Chrome을 찾지 못했습니다. 설정 → 실행 환경에서 브라우저를 확인하세요." };
    case "INCOMPLETE":
      return { status: "error", error: "페이지에서 읽을 내용을 찾지 못했습니다." };
    default:
      switch (result.reason) {
        case "timeout":
          return { status: "error", error: "페이지가 제한 시간 안에 열리지 않았습니다. 잠시 후 다시 읽으세요." };
        case "no_profile":
          return { status: "error", error: "ego lite에 사용할 프로필이 없습니다. ego lite에서 프로필을 만든 뒤 다시 읽으세요." };
        case "browser_start":
          return { status: "error", error: "{0}을 시작하지 못했습니다. 설정 → 실행 환경에서 브라우저를 확인하세요.", errorArgs: [browser] };
        case "browser_prompt":
          return { status: "error", error: "사이트가 {0}에 권한 요청 창을 띄웠습니다. 창에서 요청을 처리한 뒤 다시 읽으세요.", errorArgs: [browser] };
        default:
          return { status: "error", error: "페이지를 읽지 못했습니다. {0}이 실행 중인지 확인한 뒤 다시 읽으세요.", errorArgs: [browser] };
      }
  }
}

const shortUrl = (url: string) => url.replace(/^https?:\/\//u, "").replace(/[?#].*$/u, "");

/**
 * One block per attachment, appended to the message. The CLI never receives a file or a path:
 * this text goes through the same on-device masking and send review as the typed message.
 */
export function attachmentBlock(name: string, text: string) {
  // A file or page cannot open or close a block of its own: its markers are made inert.
  const body = text.trim().replace(/<(\/?)첨부/gu, "‹$1첨부");
  return `<첨부 이름="${name.replace(/["<>\n\r]/gu, " ")}">\n${body}\n</첨부>`;
}

const BLOCK = /<첨부 이름="([^"\n]*)">\n([\s\S]*?)\n<\/첨부>/gu;

/** Splits a sent message into its typed text and its attachment blocks for display. */
export function splitAttachments(text: string) {
  const files = [...text.matchAll(BLOCK)].map(([, name = "", body = ""]) => ({ name, body }));
  return { text: files.length ? text.replace(BLOCK, "").trim() : text, files };
}

export function useComposerAttachments(readPage?: ReadPage) {
  const [items, setItems] = useState<Attachment[]>([]);
  const [notice, setNotice] = useState("");
  const sequence = useRef(0);
  const count = useRef(0);

  const update = useCallback((id: string, change: Partial<Attachment>) => {
    setItems((rows) => rows.map((row) => (row.id === id ? { ...row, ...change } : row)));
  }, []);

  const add = useCallback((files: File[]) => {
    if (!files.length) return;
    const room = Math.max(0, MAX_ATTACHMENTS - count.current);
    setNotice(files.length > room ? "한 번에 {0}개까지 첨부할 수 있습니다." : "");
    const accepted = files.slice(0, room);
    count.current += accepted.length;
    const rows = accepted.map((file): Attachment => {
      sequence.current += 1;
      const id = `attachment-${sequence.current}`;
      return file.size > MAX_ATTACHMENT_BYTES
        ? { id, kind: "file", name: file.name, status: "error", error: "10MB보다 큰 파일은 첨부할 수 없습니다." }
        : { id, kind: "file", name: file.name, status: "uploading" };
    });
    setItems((current) => [...current, ...rows]);
    rows.forEach((row, index) => {
      if (row.status !== "uploading") return;
      uploadFile(accepted[index]!)
        .then((result) => {
          const text = result.parsed_text?.trim();
          update(row.id, !text ? { status: "error", error: "이 파일에서 보낼 수 있는 텍스트를 찾지 못했습니다." }
            : Array.from(text).length > MAX_ATTACHMENT_CHARS
              ? { status: "error", error: "본문이 32,000자를 넘어 보낼 수 없습니다." }
              : { status: "ready", text, fileId: result.id });
        })
        .catch((reason: unknown) => update(row.id, {
          status: "error",
          error: reason instanceof Error && reason.message ? reason.message : "첨부하지 못했습니다.",
        }));
    });
  }, [update]);

  const read = useCallback((id: string, url: string) => {
    if (!readPage) return;
    update(id, { status: "uploading", error: undefined, errorArgs: undefined });
    readPage(url)
      .then((result) => update(id, webOutcome(result)))
      .catch((reason: unknown) => update(id, {
        status: "error",
        error: reason instanceof Error && reason.message ? reason.message : "페이지를 읽지 못했습니다.",
      }));
  }, [readPage, update]);

  const addPage = useCallback((url: string) => {
    if (count.current >= MAX_ATTACHMENTS) {
      setNotice("한 번에 {0}개까지 첨부할 수 있습니다.");
      return;
    }
    count.current += 1;
    sequence.current += 1;
    const id = `attachment-${sequence.current}`;
    setItems((current) => [...current, { id, kind: "web", name: shortUrl(url), url, status: "uploading" }]);
    read(id, url);
  }, [read]);

  const retry = useCallback((id: string) => {
    const item = items.find((row) => row.id === id);
    if (item?.kind === "web" && item.url) read(id, item.url);
  }, [items, read]);

  const remove = useCallback((id: string) => {
    setNotice("");
    count.current = Math.max(0, count.current - 1);
    setItems((current) => current.filter((item) => item.id !== id));
  }, []);

  const clear = useCallback(() => {
    setNotice("");
    count.current = 0;
    setItems([]);
  }, []);

  /** Removes the chips that were sent; ones added while sending stay for the next message. */
  const removeMany = useCallback((ids: readonly string[]) => {
    count.current = Math.max(0, count.current - ids.length);
    setItems((current) => current.filter((item) => !ids.includes(item.id)));
  }, []);

  const ready = items.length > 0 && items.every((item) => item.status === "ready");
  const blocked = items.some((item) => item.status !== "ready");
  const text = ready ? items.map((item) => attachmentBlock(
    item.kind === "web" ? `웹 페이지 ${item.url}` : item.name, item.text ?? "",
  )).join("\n\n") : "";
  const ids = items.map((item) => item.id);
  const fileIds = items
    .filter((item) => item.kind === "file" && item.status === "ready" && item.fileId)
    .map((item) => item.fileId!);
  return {
    items,
    notice,
    add,
    addPage,
    retry,
    remove,
    removeMany,
    clear,
    ready,
    blocked,
    text,
    ids,
    fileIds,
  };
}

export type ComposerAttachments = ReturnType<typeof useComposerAttachments>;

export function AttachmentChips({ attachments }: { attachments: ComposerAttachments }) {
  const ui = useWorkspaceText();
  const { items, notice, remove, retry } = attachments;
  if (!items.length && !notice) return null;
  return (
    <div data-composer-attachments className="grid gap-1 px-1">
      {items.length > 0 && (
        <ul aria-label={ui("보낼 첨부 {0}개", [items.length])} className="flex flex-wrap gap-1">
          {items.map((item) => (
            <li key={item.id} data-attachment-status={item.status}
              className="bg-muted text-meta flex max-w-full min-w-0 items-center gap-1.5 rounded-md py-0.5 pr-0.5 pl-2">
              {item.status === "uploading"
                ? <LoaderCircle aria-hidden="true" className="size-3.5 shrink-0 motion-safe:animate-spin" />
                : item.status === "error" || item.status === "waiting"
                  ? <TriangleAlert aria-hidden="true" className={`size-3.5 shrink-0 ${item.status === "error" ? "text-status-danger" : "text-status-warning"}`} />
                  : item.kind === "web"
                    ? <Globe aria-hidden="true" className="size-3.5 shrink-0" />
                    : <FileText aria-hidden="true" className="size-3.5 shrink-0" />}
              <span className="min-w-0 truncate" title={item.url ?? item.name}>{item.name}</span>
              <span className={item.status === "error" ? "text-status-danger"
                : item.status === "waiting" ? "text-status-warning" : "text-muted-foreground"}>
                {item.status === "uploading" ? ui("읽는 중") : item.status === "error" || item.status === "waiting"
                  ? ui(item.error ?? "첨부하지 못했습니다.", item.errorArgs)
                  : ui(item.truncated ? "{0}자 · 앞부분만" : "{0}자", [Array.from(item.text ?? "").length.toLocaleString()])}
              </span>
              {(item.status === "waiting" || (item.status === "error" && item.kind === "web")) && (
                <Button type="button" variant="ghost" size="compact" className="h-6 min-h-6 px-1.5"
                  onClick={() => retry(item.id)}>
                  <RotateCw aria-hidden="true" />{ui("다시 읽기")}
                </Button>
              )}
              <Button type="button" variant="ghost" size="icon-sm" className="size-6"
                aria-label={ui("{0} 첨부 빼기", [item.name])} title={ui("{0} 첨부 빼기", [item.name])}
                onClick={() => remove(item.id)}>
                <X aria-hidden="true" />
              </Button>
            </li>
          ))}
        </ul>
      )}
      {notice && <p role="status" className="text-meta text-status-warning">{ui(notice, [MAX_ATTACHMENTS])}</p>}
    </div>
  );
}

/** Hidden file input behind a compact button; the input is cleared so the same file can be chosen again. */
export function AttachmentPicker({ onFiles, disabled, compact }: {
  onFiles: (files: File[]) => void;
  disabled?: boolean;
  compact?: boolean;
}) {
  const ui = useWorkspaceText();
  const input = useRef<HTMLInputElement>(null);
  return (
    <>
      <input ref={input} type="file" multiple hidden tabIndex={-1} aria-hidden="true"
        onChange={(event) => {
          onFiles(Array.from(event.currentTarget.files ?? []));
          event.currentTarget.value = "";
        }} />
      <Button type="button" variant="ghost" size={compact ? "icon-sm" : "compact"} disabled={disabled}
        aria-label={compact ? ui("파일 첨부") : undefined} title={ui("파일 첨부 · 붙여넣기와 끌어 놓기도 됩니다")}
        onClick={() => input.current?.click()}>
        <Paperclip aria-hidden="true" />{!compact && ui("파일 첨부")}
      </Button>
    </>
  );
}

/** A sent message's attachments, collapsed to their names until opened. */
export function SentAttachments({ files }: { files: { name: string; body: string }[] }) {
  const ui = useWorkspaceText();
  if (!files.length) return null;
  return (
    <ul aria-label={ui("첨부 파일 {0}개", [files.length])} className="mt-1 grid gap-1">
      {files.map((file, index) => (
        <li key={`${file.name}-${index}`}>
          <details className="text-meta">
            <summary className="flex cursor-pointer items-center gap-1.5">
              <FileText aria-hidden="true" className="size-3.5 shrink-0" />
              <span className="min-w-0 truncate">{file.name}</span>
              <span className="text-muted-foreground">{ui("{0}자", [Array.from(file.body).length.toLocaleString()])}</span>
            </summary>
            <p className="bg-background/60 mt-1 max-h-48 overflow-y-auto rounded-md p-2 whitespace-pre-wrap">{file.body}</p>
          </details>
        </li>
      ))}
    </ul>
  );
}

/** Addresses typed in the draft, offered for an on-device read before sending. */
export function PageSuggestions({ text, attachments, disabled }: {
  text: string;
  attachments: ComposerAttachments;
  disabled?: boolean;
}) {
  const ui = useWorkspaceText();
  const taken = new Set(attachments.items.map((item) => item.url));
  const urls = draftUrls(text).filter((url) => !taken.has(url)).slice(0, 3);
  if (!urls.length) return null;
  return (
    <ul aria-label={ui("읽을 수 있는 웹 페이지")} className="grid gap-1 px-1">
      {urls.map((url) => (
        <li key={url} className="text-meta flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1">
          <Globe aria-hidden="true" className="text-muted-foreground size-3.5 shrink-0" />
          <span className="text-muted-foreground min-w-0 truncate" title={url}>{shortUrl(url)}</span>
          <Button type="button" variant="outline" size="compact" disabled={disabled}
            aria-label={ui("{0} 페이지를 기기에서 읽어 첨부", [shortUrl(url)])}
            onClick={() => attachments.addPage(url)}>
            {ui("페이지 읽기")}
          </Button>
          <span className="text-muted-foreground">{ui("내 브라우저에서 읽고 가명처리해 보냅니다.")}</span>
        </li>
      ))}
    </ul>
  );
}

const editable = (target: EventTarget | null) =>
  target instanceof HTMLElement &&
  (target.isContentEditable || target.closest('input, textarea, select, [contenteditable="true"]') !== null);
const ownsFileDrop = (target: EventTarget | null) =>
  target instanceof Element && target.closest('input[type="file"], [data-own-file-drop]') !== null;
const carriesFiles = (event: DragEvent) => Array.from(event.dataTransfer?.types ?? []).includes("Files");

/**
 * Files pasted or dropped anywhere on the chat screen join the composer. Text pasted into another
 * field and files dropped on a file field keep their usual behavior. Preventing the default drop also
 * stops the desktop window from navigating to a dropped file.
 */
export function useScreenFileInput(onFiles: (files: File[]) => void, composer: () => HTMLElement | null) {
  const [dragging, setDragging] = useState(false);
  const latest = useRef({ onFiles, composer });
  useEffect(() => {
    latest.current = { onFiles, composer };
  });
  useEffect(() => {
    let depth = 0;
    const take = (files: File[]) => {
      latest.current.onFiles(files);
      latest.current.composer()?.focus({ preventScroll: true });
    };
    const enter = (event: DragEvent) => {
      if (!carriesFiles(event)) return;
      depth += 1;
      setDragging(true);
    };
    const leave = (event: DragEvent) => {
      if (!carriesFiles(event)) return;
      depth = event.relatedTarget ? Math.max(0, depth - 1) : 0;
      if (!depth) setDragging(false);
    };
    const over = (event: DragEvent) => {
      if (!carriesFiles(event) || ownsFileDrop(event.target)) return;
      event.preventDefault();
      if (event.dataTransfer) event.dataTransfer.dropEffect = "copy";
    };
    const drop = (event: DragEvent) => {
      depth = 0;
      setDragging(false);
      if (!carriesFiles(event) || ownsFileDrop(event.target) || event.defaultPrevented) return;
      event.preventDefault();
      const files = Array.from(event.dataTransfer?.files ?? []);
      if (files.length) take(files);
    };
    const paste = (event: ClipboardEvent) => {
      const files = Array.from(event.clipboardData?.files ?? []);
      if (event.defaultPrevented || !files.length) return;
      if (editable(event.target) && !latest.current.composer()?.contains(event.target as Node)) return;
      event.preventDefault();
      take(files);
    };
    window.addEventListener("dragenter", enter);
    window.addEventListener("dragleave", leave);
    window.addEventListener("dragover", over);
    window.addEventListener("drop", drop);
    document.addEventListener("paste", paste);
    return () => {
      window.removeEventListener("dragenter", enter);
      window.removeEventListener("dragleave", leave);
      window.removeEventListener("dragover", over);
      window.removeEventListener("drop", drop);
      document.removeEventListener("paste", paste);
    };
  }, []);
  return dragging;
}

export function ScreenDropOverlay({ visible }: { visible: boolean }) {
  const ui = useWorkspaceText();
  if (!visible || typeof document === "undefined") return null;
  return createPortal(
    <div aria-hidden="true" data-screen-file-drop
      className="bg-background/80 pointer-events-none fixed inset-0 z-50 flex items-center justify-center p-6">
      <p className="bg-card text-body ring-ring rounded-lg px-5 py-4 font-medium shadow-lg ring-2">
        {ui("놓으면 채팅에 첨부합니다 · 최대 {0}개", [MAX_ATTACHMENTS])}
      </p>
    </div>,
    document.body,
  );
}

