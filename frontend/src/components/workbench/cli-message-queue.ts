import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { CLI_TEXT_LIMIT, FULL_DRAFT_LIMIT, planCliFollowup, planCliInput, selectedInput, type InputDestination, type InputPlan } from "./cli-input-plan";
import type { CliInputComparison } from "./cli-outbound-review";

type Selection = { id: string; fragment: number };
type LiveTarget = { run: string; endpoint: string; destination: InputDestination };
type LiveAttempt = { target: LiveTarget; id: string; text: string; selection?: Selection; remainder?: string };

export type QueuedCliMessage = {
  id: string;
  text: string;
  destination: InputDestination;
  skillIds?: string[];
  needsConfirmation: boolean;
  uncertain?: LiveAttempt;
};
export type CliQueueMemory = ReturnType<typeof createCliQueueMemory>;

export function createCliQueueMemory() {
  const rooms = new Map<string, QueuedCliMessage[]>();
  const listeners = new Set<(room: string, items: QueuedCliMessage[]) => void>();
  return {
    get: (room: string) => rooms.get(room),
    save(room: string, items: QueuedCliMessage[]) {
      if (items.length) rooms.set(room, items);
      else rooms.delete(room);
      listeners.forEach((notify) => notify(room, items));
    },
    subscribe(listener: (room: string, items: QueuedCliMessage[]) => void) {
      listeners.add(listener);
      return () => { listeners.delete(listener); };
    },
  };
}

type Options = {
  room: string | null;
  memory?: CliQueueMemory;
  active: boolean;
  phase?: string;
  run?: string | null;
  stopUnconfirmed?: boolean;
  live?: LiveTarget;
  canInterrupt: boolean;
  canStart: (destination: InputDestination) => boolean;
  sendNext: (item: QueuedCliMessage, text: string, selection?: Selection) => boolean;
  stop: () => void;
  onQueued: (run: string, comparison: CliInputComparison) => void;
};

function liveFor(item: QueuedCliMessage, live?: LiveTarget) {
  const destination = live?.destination;
  return destination && destination.engine === item.destination.engine && destination.model === item.destination.model &&
    destination.effort === item.destination.effort && Boolean(destination.fast) === Boolean(item.destination.fast) ? live : undefined;
}

function focusComposer() {
  if (document.activeElement === document.body || document.activeElement?.closest("[data-cli-queue]")) {
    document.getElementById("cli-message-input")?.focus({ preventScroll: true });
  }
}

export function useCliMessageQueue(options: Options) {
  const { memory, room, active, run, phase, stopUnconfirmed, canStart } = options;
  const latest = useRef(options);
  latest.current = options;
  const [items, setItems] = useState(() => options.room ? options.memory?.get(options.room) ?? [] : []);
  const queue = useRef(items);
  const mounted = useRef(false);
  const sending = useRef<string | null>(null);
  const [sendingId, setSendingId] = useState<string | null>(null);
  const [review, setReview] = useState<{ id: string; plan: InputPlan; live?: LiveTarget }>();
  const [error, setError] = useState<string>();
  const [receipt, setReceipt] = useState<{ run: string; preview: string }>();
  const [exhaustedRun, setExhaustedRun] = useState<string>();
  const [interrupt, setInterrupt] = useState<{ id: string; run: string }>();
  const interruptOpener = useRef<HTMLButtonElement | null>(null);
  const [afterStop, setAfterStop] = useState<{ id: string; run: string }>();

  useLayoutEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);
  useLayoutEffect(() => {
    if (!memory || !room) return;
    if (queue.current.length && !memory.get(room)) memory.save(room, queue.current);
    return memory.subscribe((changedRoom, next) => {
      if (changedRoom !== room || queue.current === next) return;
      queue.current = next;
      setItems(next);
    });
  }, [memory, room]);

  function replace(next: QueuedCliMessage[]) {
    queue.current = next;
    const { memory, room } = latest.current;
    if (room) memory?.save(room, next);
    setItems(next);
  }

  function update(item: QueuedCliMessage, next?: QueuedCliMessage) {
    replace(queue.current.flatMap((entry) => entry.id === item.id ? next ? [next] : [] : [entry]));
  }

  function add(text: string, destination: InputDestination, skillIds?: string[]) {
    if (Array.from(text).length > FULL_DRAFT_LIMIT) {
      setError("초안은 최대 32,000자까지 검사할 수 있습니다.");
      return false;
    }
    replace([
      ...queue.current,
      {
        id: crypto.randomUUID(),
        text,
        destination,
        ...(skillIds?.length ? { skillIds } : {}),
        needsConfirmation: false,
      },
    ]);
    setError(undefined);
    return true;
  }

  function drop(item: QueuedCliMessage) {
    if (sending.current === item.id) return;
    if (review?.id === item.id) setReview(undefined);
    if (afterStop?.id === item.id) setAfterStop(undefined);
    update(item);
    setError(undefined);
    focusComposer();
  }

  function canSend(item: QueuedCliMessage) {
    if (sending.current || afterStop) return false;
    if (item.uncertain) return item.uncertain.target.endpoint === options.live?.endpoint;
    return options.active ? Boolean(liveTarget(item, options.live) || options.canInterrupt) : options.canStart(item.destination);
  }

  function liveTarget(item: QueuedCliMessage, target?: LiveTarget) {
    return item.uncertain || target?.run !== exhaustedRun ? liveFor(item, target) : undefined;
  }

  async function dispatch(item: QueuedCliMessage, fragment?: number) {
    const source = latest.current;
    const live = liveTarget(item, source.live);
    if (sending.current || !queue.current.includes(item) || !source.room) return;
    if (source.active ? !live : !source.canStart(item.destination)) return;
    if (item.uncertain && item.uncertain.target.endpoint !== live?.endpoint) return;
    const selected = fragment === undefined || review?.id !== item.id ? null : selectedInput(review.plan, fragment);
    if (fragment !== undefined && (!selected || review?.live?.endpoint !== live?.endpoint)) return;

    setError(undefined);
    setReview(undefined);
    sending.current = item.id;
    setSendingId(item.id);
    try {
      if (!item.uncertain && !selected && Array.from(item.text).length > CLI_TEXT_LIMIT) {
        const plan = live
          ? await planCliFollowup(live.endpoint, item.text, item.destination.allowScheduleText)
          : await planCliInput(source.room, item.text, item.destination);
        const now = latest.current;
        if (mounted.current && (live ? now.live?.endpoint === live.endpoint : !now.active)) {
          setReview({ id: item.id, plan, live });
        }
        return;
      }
      const text = selected?.text ?? item.text.trim();
      const selection = fragment !== undefined && review ? { id: review.plan.id, fragment } : undefined;
      const remainder = selected?.remainder;
      if (live) {
        const attempt = item.uncertain ?? { target: live, id: crypto.randomUUID(), text, selection, remainder };
        update(item, { ...item, uncertain: attempt });
        const response = await fetch(live.endpoint, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            text: attempt.text,
            attempt: attempt.id,
            selection: attempt.selection,
            ...(item.destination.allowScheduleText ? { allow_schedule_text: true } : {}),
          }),
        });
        const result = await response.json();
        function record(next?: QueuedCliMessage) {
          if (source.memory && source.room) {
            const stored = source.memory.get(source.room) ?? [];
            if (stored.some((entry) => entry.id === item.id && entry.uncertain?.id === attempt.id)) {
              source.memory.save(source.room, stored.flatMap((entry) => entry.id === item.id ? next ? [next] : [] : [entry]));
            }
          } else if (mounted.current) update(item, next);
        }
        if (!response.ok || result.queued !== true || typeof result.preview !== "string") {
          if (response.status === 400 && result.error?.code === "CLI_FOLLOWUP_NOT_ACCEPTED") {
            if (!item.uncertain) record({ ...item, needsConfirmation: true });
            if (mounted.current && source.phase === "running" && result.error.details?.available === false) {
              setExhaustedRun(live.run);
            }
          } else if (response.status === 422) {
            record({ ...item, uncertain: undefined, needsConfirmation: true });
          }
          const message = result.error?.message ?? result.detail;
          throw new Error(typeof message === "string" ? message : "추가 입력의 전달을 확인하지 못했습니다.");
        }
        record(attempt.remainder
          ? {
              ...item,
              text: attempt.remainder,
              destination: { ...item.destination, allowScheduleText: true },
              uncertain: undefined,
              needsConfirmation: true,
            }
          : undefined);
        if (!mounted.current) return;
        if (result.available === false) setExhaustedRun(live.run);
        setReceipt({ run: live.run, preview: result.preview });
        source.onQueued(live.run, { id: attempt.id, original: attempt.text, masked: result.preview, queued: true });
      } else {
        if (!source.sendNext(item, text, selection)) return;
        update(
          item,
          remainder
            ? {
                ...item,
                text: remainder,
                destination: { ...item.destination, allowScheduleText: true },
                needsConfirmation: true,
              }
            : undefined,
        );
      }
      focusComposer();
    } catch (failure) {
      if (mounted.current) setError(failure instanceof Error ? failure.message : "입력을 확인하지 못했습니다.");
    } finally {
      sending.current = null;
      if (mounted.current) setSendingId(null);
    }
  }

  function sendNow(item: QueuedCliMessage, opener: HTMLButtonElement) {
    if (!canSend(item)) return;
    if (options.active && !liveTarget(item, options.live) && options.run) {
      interruptOpener.current = opener;
      setInterrupt({ id: item.id, run: options.run });
    } else {
      void dispatch(item);
    }
  }

  function confirmInterrupt() {
    if (!interrupt || !queue.current.some(({ id }) => id === interrupt.id)) return;
    setInterrupt(undefined);
    if (options.run !== interrupt.run) return;
    if (options.active && !options.canInterrupt && options.phase !== "saving") return;
    setAfterStop(interrupt);
    if (options.canInterrupt) options.stop();
  }

  const visibleReview = review && (review.live ? review.live.endpoint === options.live?.endpoint : !options.active)
    ? review : undefined;
  const dispatchPending = useRef(dispatch);
  dispatchPending.current = dispatch;
  useEffect(() => {
    if (active || sending.current || visibleReview || interrupt) return;
    if (afterStop) {
      const item = queue.current.find(({ id }) => id === afterStop.id);
      if (item && run === afterStop.run && !stopUnconfirmed && (phase === "stopped" || phase === "saved")) {
        if (!canStart(item.destination)) return;
        void dispatchPending.current(item);
      }
      setAfterStop(undefined);
      return;
    }
    const [next] = queue.current;
    if (phase === "saved" && next && !next.needsConfirmation && !next.uncertain &&
        Array.from(next.text).length <= CLI_TEXT_LIMIT && canStart(next.destination)) {
      void dispatchPending.current(next);
    }
  }, [active, run, phase, stopUnconfirmed, canStart, items, sendingId, visibleReview, interrupt, afterStop]);

  return {
    items, add, drop, sendingId, canSend, sendNow, error,
    receipt: receipt?.run === options.run ? receipt?.preview : undefined,
    review: visibleReview,
    confirmReview: (fragment: number) => {
      const item = items.find(({ id }) => id === visibleReview?.id);
      if (item) void dispatch(item, fragment);
    },
    interrupt,
    cancelInterrupt: () => {
      setInterrupt(undefined);
      const opener = interruptOpener.current;
      interruptOpener.current = null;
      requestAnimationFrame(() => {
        if (opener?.isConnected && !opener.disabled) opener.focus({ preventScroll: true });
        else focusComposer();
      });
    },
    confirmInterrupt,
    closeReview: () => setReview(undefined),
  };
}
