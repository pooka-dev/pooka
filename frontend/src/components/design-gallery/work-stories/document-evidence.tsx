"use client";

import { FileSearch } from "lucide-react";
import { type Ref, useRef } from "react";
import {
  Button,
  Dialog,
  DialogClose,
  DialogContent,
  DialogDescription,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui";
import type { DocumentCopy } from "./document-messages";

export function DocumentEvidence({
  copy,
  onReviewed,
  reviewed,
  triggerRef,
}: {
  copy: DocumentCopy;
  onReviewed: () => void;
  reviewed: boolean;
  triggerRef: Ref<HTMLButtonElement>;
}) {
  const title = useRef<HTMLHeadingElement>(null);

  return (
    <Dialog>
      <DialogTrigger asChild>
        <Button
          ref={triggerRef}
          type="button"
          variant="outline"
          className="ds-outline-action ds-control-box max-w-full pl-3.5"
        >
          <FileSearch aria-hidden="true" />
          {copy.openEvidence}
        </Button>
      </DialogTrigger>
      <DialogContent
        className="max-h-[90dvh] w-[calc(100%_-_2rem)] overflow-y-auto rounded-[12px] p-4 text-left sm:rounded-[12px] [&>button:last-child]:hidden!"
        onOpenAutoFocus={(event) => {
          event.preventDefault();
          title.current?.focus();
        }}
      >
        <div className="min-w-0 space-y-2">
          <DialogTitle ref={title} tabIndex={-1} className="ds-title">
            {copy.evidence}
          </DialogTitle>
          <DialogDescription className="ds-body text-foreground wrap-anywhere">
            {copy.source} · {copy.location}
          </DialogDescription>
        </div>
        <blockquote className="bg-muted ds-body border-l-2 p-3 font-medium">
          {copy.excerpt}
        </blockquote>
        <div className="flex flex-wrap justify-end gap-2">
          <DialogClose asChild>
            <Button
              type="button"
              variant="ghost"
              className="ds-control-box ds-confirmation-control"
            >
              {copy.close}
            </Button>
          </DialogClose>
          {!reviewed && (
            <DialogClose asChild>
              <Button
                type="button"
                className="ds-control-box ds-confirmation-control"
                onClick={onReviewed}
              >
                {copy.markReviewed}
              </Button>
            </DialogClose>
          )}
        </div>
      </DialogContent>
    </Dialog>
  );
}
