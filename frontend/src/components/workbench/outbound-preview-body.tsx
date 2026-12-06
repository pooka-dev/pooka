import { useWorkspaceText } from "@/lib/workspace-copy";
import { outboundReviewText } from "./outbound-review-copy";
import type { OutboundPreview } from "./outbound-review";
import { disclosureClass, hintClass } from "./shared";

export function OutboundPreviewBody({
  preview,
  excerpts,
}: {
  preview: OutboundPreview;
  excerpts: { evidence_ref: string; location: string }[];
}) {
  const ui = useWorkspaceText();
  const messages = Array.isArray(preview.payload.messages) ? preview.payload.messages : [];
  const text = (key: Parameters<typeof outboundReviewText>[1]) =>
    outboundReviewText(ui.locale, key);
  const residual = (preview.residual_text ?? []).map((place) =>
    place.evidence_ref
      ? (excerpts.find((e) => e.evidence_ref === place.evidence_ref)?.location ?? place.evidence_ref)
      : place.target_ref
        ? text("residualTarget")
        : text("residualInstruction"),
  );
  return (
    <div className="min-w-0 space-y-3">
      <dl className="text-body min-w-0 space-y-2 wrap-anywhere">
        <div>
          <dt className="font-medium">{outboundReviewText(ui.locale, "scope")}</dt>
          <dd>
            <ul className="list-disc space-y-1 pl-5">
              {excerpts.map((excerpt) => (
                <li key={excerpt.evidence_ref}>{excerpt.location}</li>
              ))}
            </ul>
          </dd>
        </div>
        {residual.length > 0 && (
          <div>
            <dt className="font-medium">{text("residualPlaces")}</dt>
            <dd>
              <ul className="list-disc space-y-1 pl-5">
                {[...new Set(residual)].map((place) => (
                  <li key={place}>{place}</li>
                ))}
              </ul>
            </dd>
          </div>
        )}
        <div>
          <dt className="font-medium">{ui("받는 주소")}</dt>
          <dd>{preview.destination}</dd>
        </div>
      </dl>
      {messages.length > 0 && (
        <div
          role="region"
          // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- Keep the scrollable preview keyboard-accessible.
          tabIndex={0}
          aria-label={outboundReviewText(ui.locale, "maskedBody")}
          className="text-body bg-muted rounded-card focus-visible:outline-ring max-h-64 min-w-0 space-y-2 overflow-auto p-2 focus-visible:outline-2 focus-visible:outline-offset-2"
        >
          {messages.map((message, i) => (
            <pre key={i} className="wrap-anywhere whitespace-pre-wrap">
              {typeof message?.content === "string" ? message.content : JSON.stringify(message)}
            </pre>
          ))}
        </div>
      )}
      <details>
        <summary className={disclosureClass}>
          {ui("전체 전송 본문 · {0}바이트", [preview.body_bytes.toLocaleString(ui.locale)])}
        </summary>
        <p className={hintClass}>
          SHA-256 <span className="font-mono break-all">{preview.body_sha256}</span>
        </p>
        <pre
          data-testid="outbound-body"
          role="region"
          // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- Keep the exact scrollable body keyboard-accessible.
          tabIndex={0}
          aria-label={ui("전체 전송 본문")}
          className="text-meta bg-muted rounded-card focus-visible:outline-ring max-h-60 min-w-0 overflow-auto p-2 wrap-anywhere whitespace-pre-wrap focus-visible:outline-2 focus-visible:outline-offset-2"
        >
          {preview.body}
        </pre>
      </details>
    </div>
  );
}
