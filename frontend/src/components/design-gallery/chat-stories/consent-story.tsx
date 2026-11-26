"use client";

import { useCallback, useEffect, useId, useRef, useState } from "react";
import { ArrowUpRight, FileText } from "lucide-react";

import { Button, Checkbox, Label } from "@/components/ui";
import { storyMessages, type StoryLocale } from "./messages";

type TransferOutcome = "scoped" | "expired" | "sent" | "declined";

const previewLifetimeMs = 90_000;

export function ConsentStory({ locale = "ko" }: { locale?: StoryLocale }) {
  const copy = storyMessages[locale].consent;
  const [includeChange, setIncludeChange] = useState(false);
  const [preview, setPreview] = useState<{ includesChange: boolean } | null>(null);
  const [agreed, setAgreed] = useState(false);
  const [outcome, setOutcome] = useState<TransferOutcome | null>(null);
  const id = useId();
  const previewButton = useRef<HTMLButtonElement>(null);
  const previewControls = useRef<HTMLElement>(null);

  const closePreview = useCallback((result: TransferOutcome) => {
    if (previewControls.current?.contains(document.activeElement)) {
      previewButton.current?.focus({ preventScroll: true });
    }
    setPreview(null);
    setAgreed(false);
    setOutcome(result);
  }, []);

  useEffect(() => {
    if (!preview) return;
    const timeout = window.setTimeout(() => closePreview("expired"), previewLifetimeMs);
    return () => window.clearTimeout(timeout);
  }, [closePreview, preview]);

  const payload = preview
    ? {
        purpose: "compare_document_change",
        excerpt: copy.excerpt,
        ...(preview.includesChange && { changes: [copy.change] }),
      }
    : null;

  return (
    <section aria-labelledby={`${id}-title`} className="ds-surface min-w-0 space-y-3">
      <div className="border-border flex items-center gap-2 border-b pb-3">
        <FileText aria-hidden className="text-muted-foreground size-5 shrink-0" />
        <h3 id={`${id}-title`} className="ds-heading">
          {copy.title}
        </h3>
      </div>
      <dl className="ds-body space-y-2">
        <div>
          <dt className="font-medium">{copy.destinationLabel}</dt>
          <dd>{copy.destination}</dd>
        </div>
        <div>
          <dt className="font-medium">{copy.purposeLabel}</dt>
          <dd>{copy.purpose}</dd>
        </div>
        <div>
          <dt className="font-medium">{copy.scopeLabel}</dt>
          <dd>{includeChange ? copy.expanded : copy.basic}</dd>
        </div>
      </dl>
      <Label htmlFor={`${id}-scope`} className="flex min-h-8 items-center gap-2">
        <Checkbox
          id={`${id}-scope`}
          className="ds-control size-6 shrink-0"
          checked={includeChange}
          onCheckedChange={(checked) => {
            setIncludeChange(checked === true);
            if (preview) closePreview("scoped");
          }}
        />
        {copy.includeChange}
      </Label>
      <Button
        ref={previewButton}
        type="button"
        variant={preview ? "outline" : "default"}
        className={preview ? "ds-outline-action ds-control-box" : "ds-control-box"}
        onClick={() => {
          setPreview({ includesChange: includeChange });
          setAgreed(false);
          setOutcome(null);
        }}
      >
        {preview || outcome ? copy.refresh : copy.preview}
      </Button>
      <p role="status" className={outcome === "sent" ? "ds-status-success ds-body" : "ds-body"}>
        {outcome ? copy[outcome] : null}
      </p>
      {preview && payload && (
        <section
          ref={previewControls}
          aria-labelledby={`${id}-preview`}
          className="border-border min-w-0 space-y-2 border-t pt-3"
        >
          <h4 id={`${id}-preview`} className="ds-heading">
            {copy.ready}
          </h4>
          <div className="ds-body bg-muted space-y-1 rounded-lg p-3">
            <p>{payload.excerpt}</p>
            {preview.includesChange && <p>{copy.change}</p>}
          </div>
          <details>
            <summary className="ds-control-text ds-link w-fit cursor-pointer">
              {copy.fullJson}
            </summary>
            <pre className="ds-code bg-muted mt-2 rounded-lg p-3 wrap-anywhere whitespace-pre-wrap">
              {JSON.stringify(payload, null, 2)}
            </pre>
          </details>
          <p className="ds-body">{copy.duration}</p>
          <Label htmlFor={`${id}-agree`} className="flex min-h-8 items-center gap-2">
            <Checkbox
              id={`${id}-agree`}
              className="ds-control size-6 shrink-0"
              checked={agreed}
              onCheckedChange={(checked) => setAgreed(checked === true)}
            />
            {copy.agree}
          </Label>
          <div className="flex flex-wrap gap-2">
            <Button
              type="button"
              className="ds-control-box ds-confirmation-control pl-3.5"
              disabled={!agreed}
              onClick={() => closePreview("sent")}
            >
              <ArrowUpRight aria-hidden />
              {copy.send}
            </Button>
            <Button
              type="button"
              variant="ghost"
              className="ds-control-box ds-confirmation-control"
              onClick={() => closePreview("declined")}
            >
              {copy.decline}
            </Button>
            <Button
              type="button"
              variant="ghost"
              className="ds-control-box ds-confirmation-control"
              onClick={() => closePreview("expired")}
            >
              {copy.expire}
            </Button>
          </div>
        </section>
      )}
    </section>
  );
}
