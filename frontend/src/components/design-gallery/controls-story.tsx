"use client";

import { useTranslations } from "next-intl";
import { Trash2, X } from "lucide-react";
import { useEffect, useRef, useState, type FormEvent } from "react";

import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
  Badge,
  Button,
  FormField,
  IconButton,
  Input,
} from "@/components/ui";

const actionVariants = [
  { variant: "default", label: "defaultAction" },
  { variant: "secondary", label: "secondaryAction" },
  { variant: "outline", label: "outlineAction" },
  { variant: "ghost", label: "ghostAction" },
] as const;

type Cadence = "daily" | "weekly";

export function ControlsStory() {
  const [activeAction, setActiveAction] = useState<(typeof actionVariants)[number]["label"]>();
  const t = useTranslations("gallery");
  return (
    <div className="space-y-6">
      <section className="space-y-3">
        <h3 className="ds-heading">{t("actions")}</h3>
        <div className="flex flex-wrap gap-2">
          {actionVariants.map(({ variant, label }) => (
            <Button
              key={label}
              type="button"
              variant={variant}
              className={
                variant === "outline" ? "ds-outline-action ds-control-box" : "ds-control-box"
              }
              onClick={() => setActiveAction(label)}
            >
              {t(label)}
            </Button>
          ))}
        </div>
        <p role="status" className="ds-body">
          {activeAction ? t("lastAction", { action: t(activeAction) }) : t("initialAction")}
        </p>
      </section>
      <div className="border-border grid gap-6 border-t pt-5 @2xl:grid-cols-2">
        <FormStory />
        <ConfirmationStory />
      </div>
    </div>
  );
}

function FormStory() {
  const t = useTranslations("gallery");
  const [name, setName] = useState("");
  const [cadence, setCadence] = useState<Cadence>("weekly");
  const [saved, setSaved] = useState<{ name: string; cadence: Cadence }>();
  const [state, setState] = useState<"idle" | "invalid" | "pending" | "saved">("idle");
  const input = useRef<HTMLInputElement>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  useEffect(() => () => clearTimeout(timer.current), []);
  useEffect(() => {
    if (state === "invalid") input.current?.focus();
  }, [state]);

  function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (state === "pending") return;
    const value = name.trim();
    if (!value) {
      setState("invalid");
      return;
    }
    setState("pending");
    timer.current = setTimeout(() => {
      setSaved({ name: value, cadence });
      setState("saved");
    }, 650);
  }

  return (
    <section className="min-w-0 space-y-3">
      <h3 className="ds-heading">{t("form")}</h3>
      <form onSubmit={save} noValidate className="space-y-3">
        <div className="grid gap-2 @sm:grid-cols-[minmax(0,1fr)_minmax(7rem,1fr)]">
          <FormField
            label={t("formLabel")}
            htmlFor="sample-schedule-name"
            required
            description={
              state === "invalid" ? undefined : <span className="ds-meta">{t("formHint")}</span>
            }
            error={state === "invalid" ? t("formError") : undefined}
          >
            <Input
              ref={input}
              className="ds-control ds-control-box"
              required
              value={name}
              readOnly={state === "pending"}
              maxLength={80}
              onChange={(event) => {
                setName(event.target.value);
                setState("idle");
              }}
            />
          </FormField>
          <FormField label={t("formCadence")} htmlFor="sample-schedule-cadence">
            <select
              className="ds-control ds-control-box bg-background block w-full rounded-md border px-3"
              value={cadence}
              disabled={state === "pending"}
              onChange={(event) => setCadence(event.target.value === "daily" ? "daily" : "weekly")}
            >
              <option value="daily">{t("daily")}</option>
              <option value="weekly">{t("weekly")}</option>
            </select>
          </FormField>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button type="submit" disabled={state === "pending"} className="ds-control-box">
            {state === "pending" ? t("formPending") : t("formSave")}
          </Button>
          <IconButton
            type="button"
            variant="outline"
            aria-label={t("formClear")}
            disabled={state === "pending" || !name}
            className="ds-outline-action ds-control-box ds-square-control"
            onClick={() => {
              setName("");
              setState("idle");
              input.current?.focus();
            }}
          >
            <X aria-hidden />
          </IconButton>
        </div>
        <p
          role="status"
          className={
            state === "saved" ? "ds-status-success ds-body [overflow-wrap:anywhere]" : "ds-body"
          }
        >
          {state === "pending"
            ? t("formPending")
            : state === "saved" && saved
              ? t("formSuccess", { name: saved.name, cadence: t(saved.cadence) })
              : ""}
        </p>
      </form>
    </section>
  );
}

function ConfirmationStory() {
  const t = useTranslations("gallery");
  const [removed, setRemoved] = useState(false);
  const trigger = useRef<HTMLButtonElement>(null);
  const restore = useRef<HTMLButtonElement>(null);

  return (
    <section className="min-w-0 space-y-3">
      <h3 className="ds-heading">{t("confirmation")}</h3>
      <div className="ds-surface flex min-w-0 flex-wrap items-center justify-between gap-2">
        {removed ? (
          <p role="status" className="ds-body">
            {t("removed")}
          </p>
        ) : (
          <Badge variant="outline" className="ds-control-text max-w-full whitespace-normal">
            {t("fixtureName")}
          </Badge>
        )}
        <AlertDialog>
          <AlertDialogTrigger asChild>
            <IconButton
              ref={trigger}
              aria-label={t("deleteAction")}
              size="icon"
              className="ds-control-box ds-square-control"
              disabled={removed}
              hidden={removed}
            >
              <Trash2 aria-hidden />
            </IconButton>
          </AlertDialogTrigger>
          <AlertDialogContent
            onCloseAutoFocus={(event) => {
              if (restore.current) {
                event.preventDefault();
                restore.current.focus();
              }
            }}
          >
            <AlertDialogHeader>
              <AlertDialogTitle className="ds-title">{t("deleteTitle")}</AlertDialogTitle>
              <AlertDialogDescription className="ds-body text-foreground">
                {t("deleteDescription")}
              </AlertDialogDescription>
            </AlertDialogHeader>
            <AlertDialogFooter className="flex-row flex-wrap justify-end gap-2 sm:space-x-0">
              <AlertDialogCancel className="ds-outline-action ds-control-box ds-confirmation-control mt-0">
                {t("cancel")}
              </AlertDialogCancel>
              <AlertDialogAction asChild>
                <Button
                  type="button"
                  variant="destructive"
                  className="ds-control-box ds-confirmation-control"
                  onClick={() => setRemoved(true)}
                >
                  {t("deleteAction")}
                </Button>
              </AlertDialogAction>
            </AlertDialogFooter>
          </AlertDialogContent>
        </AlertDialog>
      </div>
      {removed && (
        <Button
          ref={restore}
          type="button"
          variant="outline"
          className="ds-outline-action ds-control-box"
          onClick={() => {
            setRemoved(false);
            requestAnimationFrame(() => trigger.current?.focus());
          }}
        >
          {t("restore")}
        </Button>
      )}
    </section>
  );
}
