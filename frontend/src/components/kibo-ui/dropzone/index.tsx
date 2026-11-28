"use client";

/**
 * Adapted from Kibo UI Dropzone (MIT, see ../LICENSE): https://www.kibo-ui.com/components/dropzone
 * pooka changes: a dashed drop area instead of a button that wraps the file input (interactive
 * content inside a button is invalid), Korean copy and list format, readable size limits, and
 * rejections reported through `onError` with the file name.
 */
import { useWorkspaceText, type WorkspaceText } from "@/lib/workspace-copy";
import { Upload } from "lucide-react";
import { createContext, type ReactNode, useContext } from "react";
import { type DropzoneOptions, type FileRejection, useDropzone } from "react-dropzone";

import { cn } from "@/lib/utils";

type DropzoneContextValue = {
  src?: File[];
  accept?: DropzoneOptions["accept"];
  maxSize?: number;
  maxFiles?: number;
};

const DropzoneContext = createContext<DropzoneContextValue | null>(null);

function useDropzoneContext() {
  const context = useContext(DropzoneContext);
  if (!context) throw new Error("Dropzone parts must be used within Dropzone");
  return context;
}

export function formatBytes(bytes: number): string {
  const units = ["B", "KB", "MB", "GB"];
  let size = bytes;
  let unit = 0;
  while (size >= 1024 && unit < units.length - 1) {
    size /= 1024;
    unit += 1;
  }
  return `${Number.isInteger(size) ? size : size.toFixed(1)} ${units[unit]}`;
}

const list = (items: string[], locale: string) =>
  new Intl.ListFormat(locale, { type: "conjunction" }).format(items);

export type DropzoneProps = Omit<DropzoneOptions, "onDrop" | "onError"> & {
  src?: File[];
  /** Accessible name of the drop area. */
  label: string;
  className?: string;
  onDrop?: (files: File[]) => void;
  onError?: (message: string) => void;
  children?: ReactNode;
};

function rejectionMessage(ui: WorkspaceText, rejection: FileRejection, maxSize?: number): string {
  const error = rejection.errors[0];
  const name = rejection.file.name;
  if (error?.code === "file-too-large" && maxSize)
    return ui("{0}: {1}보다 큽니다.", [name, formatBytes(maxSize)]);
  if (error?.code === "file-invalid-type") return ui("{0}: 첨부할 수 없는 형식입니다.", [name]);
  if (error?.code === "too-many-files") return ui("한 번에 첨부할 수 있는 파일 수를 넘었습니다.");
  return ui("{0}: 첨부하지 못했습니다.", [name]);
}

export const Dropzone = ({
  src,
  label,
  accept,
  maxFiles = 1,
  maxSize,
  disabled,
  className,
  onDrop,
  onError,
  children,
  ...options
}: DropzoneProps) => {
  const ui = useWorkspaceText();
  const { getRootProps, getInputProps, isDragActive } = useDropzone({
    accept,
    maxFiles,
    maxSize,
    disabled,
    ...options,
    onDrop: (accepted, rejected) => {
      const first = rejected[0];
      if (first) {
        onError?.(rejectionMessage(ui, first, maxSize));
        return;
      }
      onDrop?.(accepted);
    },
  });

  return (
    <DropzoneContext.Provider value={{ src, accept, maxSize, maxFiles }}>
      <div
        {...getRootProps({
          role: "button",
          "aria-label": label,
          "aria-disabled": disabled || undefined,
        })}
        className={cn(
          "border-input bg-card flex w-full cursor-pointer flex-col items-center justify-center gap-2 rounded-lg border border-dashed px-4 py-6 text-center",
          "hover:bg-accent focus-visible:outline-ring focus-visible:outline-2 focus-visible:outline-offset-2",
          isDragActive && "border-foreground bg-accent",
          disabled && "cursor-not-allowed opacity-60",
          className,
        )}
      >
        <input {...getInputProps()} />
        {children}
      </div>
    </DropzoneContext.Provider>
  );
};

const Icon = () => (
  <span
    aria-hidden
    className="bg-muted text-muted-foreground grid size-8 place-items-center rounded-md"
  >
    <Upload size={16} />
  </span>
);

export const DropzoneEmptyState = ({ children }: { children?: ReactNode }) => {
  const ui = useWorkspaceText();
  const { src, accept, maxSize, maxFiles } = useDropzoneContext();
  if (src?.length) return null;
  if (children) return <>{children}</>;
  const types = accept ? Object.values(accept).flat() : [];
  return (
    <>
      <Icon />
      <p className="text-sm leading-5 font-medium">
        {maxFiles === 1
          ? ui("파일 한 개를 끌어 놓거나 눌러서 고르세요")
          : ui("파일을 끌어 놓거나 눌러서 고르세요")}
      </p>
      {types.length || maxSize ? (
        <p className="text-muted-foreground text-xs leading-4">
          {[types.length ? list(types, ui.locale) : null, maxSize ? ui("{0} 이하", [formatBytes(maxSize)]) : null]
            .filter(Boolean)
            .join(" · ")}
        </p>
      ) : null}
    </>
  );
};

export const DropzoneContent = ({ children }: { children?: ReactNode }) => {
  const ui = useWorkspaceText();
  const { src } = useDropzoneContext();
  if (!src?.length) return null;
  if (children) return <>{children}</>;
  const names = src.map((file) => file.name);
  return (
    <>
      <Icon />
      <p className="w-full truncate text-sm leading-5 font-medium">
        {names.length > 3 ? ui("{0} 외 {1}개", [list(names.slice(0, 3), ui.locale), names.length - 3]) : list(names, ui.locale)}
      </p>
      <p className="text-muted-foreground text-xs leading-4">{ui("끌어 놓거나 눌러서 바꾸세요")}</p>
    </>
  );
};
