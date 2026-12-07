"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import * as React from "react";

import { Button } from "./button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "./dialog";
import { Input } from "./input";
import { Label } from "./label";

export interface ConfirmDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description?: React.ReactNode;
  confirmLabel?: string;
  cancelLabel?: string;
  /** Style the confirm button as destructive (red). */
  destructive?: boolean;
  /**
   * When set, the user must type this exact string (e.g. the org name or
   * "DELETE") to enable the confirm button — for high-stakes actions.
   */
  confirmText?: string;
  /** Show a busy state on the confirm button while the action runs. */
  loading?: boolean;
  /** Where focus goes after closing when the element that opened the dialog is gone, such as a menu item. */
  returnFocus?: HTMLElement | null;
  /** Extra content under the description, such as an error from the last attempt. */
  children?: React.ReactNode;
  onConfirm: () => void | Promise<void>;
}

/**
 * Reusable confirmation dialog for destructive / irreversible actions.
 * Optionally requires typing a phrase to confirm. Replaces ad-hoc one-click
 * deletes across KB / orgs / collections / account.
 */
export function ConfirmDialog({
  open,
  onOpenChange,
  title,
  description,
  confirmLabel = "Confirm",
  cancelLabel = "Cancel",
  destructive,
  confirmText,
  loading,
  returnFocus,
  children,
  onConfirm,
}: ConfirmDialogProps) {
  const ui = useWorkspaceText();
  const [typed, setTyped] = React.useState("");

  React.useEffect(() => {
    if (!open) setTyped("");
  }, [open]);

  const canConfirm = !loading && (!confirmText || typed.trim() === confirmText);

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="sm:max-w-md" onCloseAutoFocus={(event) => {
        if (!returnFocus?.isConnected) return;
        event.preventDefault();
        returnFocus.focus({ preventScroll: true });
      }}>
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          {description && <DialogDescription>{description}</DialogDescription>}
        </DialogHeader>
        {children}

        {confirmText && (
          <div className="space-y-1.5">
            <Label htmlFor="confirm-phrase" className="text-muted-foreground text-meta">
              {ui("Type")} <span className="text-foreground font-mono">{confirmText}</span> {ui("to confirm")}
            </Label>
            <Input
              id="confirm-phrase"
              value={typed}
              onChange={(e) => setTyped(e.target.value)}
              autoComplete="off"
              autoFocus
            />
          </div>
        )}

        <DialogFooter>
          <Button
            variant="outline"
            size="decision"
            onClick={() => onOpenChange(false)}
            disabled={loading}
          >
            {cancelLabel}
          </Button>
          <Button
            variant={destructive ? "destructive" : "default"}
            size="decision"
            disabled={!canConfirm}
            onClick={() => void onConfirm()}
          >
            {loading ? "…" : confirmLabel}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
