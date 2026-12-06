"use client";

import { useEffect, useRef, useState } from "react";
import {
  adaptOutboundFailure,
  outboundApproval,
  type OutboundApproval,
  type OutboundPreview,
  type OutboundReview,
} from "./outbound-review";

type Session =
  | { phase: "initial" | "closed" | "preparing" | "executing" }
  | {
      phase: "checked";
      review: OutboundReview;
      expiresAt: number;
      expiredPreview?: OutboundPreview;
    }
  | { phase: "execute-error"; error: unknown };

const unconfirmed = { reviewed: false, consent: false };

export function useOutboundReview(
  prepare: () => Promise<OutboundReview>,
  execute: (approval: OutboundApproval) => Promise<unknown>,
) {
  const [session, setSession] = useState<Session>({ phase: "initial" });
  const [confirmation, setConfirmation] = useState(unconfirmed);
  const busy = useRef(false);
  const review = session.phase === "checked" ? session.review : undefined;
  const preview = review && "preview" in review ? review.preview : undefined;
  const expiresAt = session.phase === "checked" ? session.expiresAt : 0;

  useEffect(() => {
    if (!preview) return;
    const timer = window.setTimeout(() => {
      if (!busy.current) expire(preview);
    }, expiresAt - Date.now());
    return () => window.clearTimeout(timer);
  }, [expiresAt, preview]);

  function expire(current: OutboundPreview) {
    setConfirmation(unconfirmed);
    setSession({
      phase: "checked",
      review: { kind: "expired" },
      expiresAt: 0,
      expiredPreview: current,
    });
  }

  function close() {
    setConfirmation(unconfirmed);
    setSession({ phase: "closed" });
  }

  async function request() {
    if (busy.current) return;
    busy.current = true;
    setConfirmation(unconfirmed);
    setSession({ phase: "preparing" });
    try {
      const result = await prepare();
      setSession({
        phase: "checked",
        review: result,
        expiresAt: "preview" in result ? Date.now() + result.preview.expires_in_seconds * 1000 : 0,
      });
    } catch (error) {
      setSession({ phase: "checked", review: adaptOutboundFailure(error), expiresAt: 0 });
    } finally {
      busy.current = false;
    }
  }

  async function submit() {
    if (busy.current || !preview) return;
    const now = Date.now();
    if (now >= expiresAt) {
      expire(preview);
      return;
    }
    const approval = outboundApproval(
      review,
      expiresAt,
      now,
      confirmation.reviewed,
      confirmation.consent,
    );
    if (!approval) return;
    busy.current = true;
    setConfirmation(unconfirmed);
    setSession({ phase: "executing" });
    try {
      await execute(approval);
      setSession({ phase: "initial" });
    } catch (error) {
      const failure = adaptOutboundFailure(error);
      if (failure.kind === "expired") expire(preview);
      else if (failure.kind === "version-conflict" || failure.kind === "blocked") {
        setSession({ phase: "checked", review: failure, expiresAt: 0 });
      } else {
        setSession({ phase: "execute-error", error });
      }
    } finally {
      busy.current = false;
    }
  }

  return {
    phase: session.phase,
    review,
    preview,
    expiredPreview: session.phase === "checked" ? session.expiredPreview : undefined,
    executeError: session.phase === "execute-error" ? session.error : undefined,
    confirmation,
    setConsent: (consent: boolean) => setConfirmation((state) => ({ ...state, consent })),
    setReviewed: (reviewed: boolean) => setConfirmation({ reviewed, consent: false }),
    request,
    submit,
    close,
  };
}
