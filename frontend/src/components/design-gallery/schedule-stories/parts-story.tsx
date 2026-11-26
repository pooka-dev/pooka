"use client";

import { CalendarClock, CircleAlert } from "lucide-react";
import { useId, useState } from "react";

import EmptyState from "@/components/8starlabs-ui/empty-state";
import PartitionBar from "@/components/8starlabs-ui/partition-bar";
import RelativeTime from "@/components/8starlabs-ui/relative-time";
import {
  Banner,
  BannerAction,
  BannerClose,
  BannerIcon,
  BannerTitle,
} from "@/components/kibo-ui/banner";
import {
  Choicebox,
  ChoiceboxIndicator,
  ChoiceboxItem,
  ChoiceboxItemDescription,
  ChoiceboxItemHeader,
  ChoiceboxItemTitle,
} from "@/components/kibo-ui/choicebox";
import { Dropzone, DropzoneContent, DropzoneEmptyState } from "@/components/kibo-ui/dropzone";
import {
  Snippet,
  SnippetCopyButton,
  SnippetHeader,
  SnippetTabsContent,
  SnippetTabsList,
  SnippetTabsTrigger,
} from "@/components/kibo-ui/snippet";
import { Status, StatusIndicator, StatusLabel } from "@/components/kibo-ui/status";
import { describeScheduleStatus } from "@/lib/schedule/status";

import { SAMPLE_NOW, SAMPLE_ZONE } from "./fixtures";
import { partsStoryMessages } from "./messages";

const ACCEPT = {
  "application/x-hwp": [".hwp"],
  "application/haansofthwpx": [".hwpx"],
  "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": [".xlsx"],
};

const COMMANDS = { login: "codex login", check: "codex --version" } as const;

export function PartsStory({ locale }: { locale: "ko" | "en" }) {
  const copy = partsStoryMessages[locale];
  const id = useId();
  const [files, setFiles] = useState<File[]>();
  const [fileError, setFileError] = useState("");
  const [scope, setScope] = useState("input");
  const [command, setCommand] = useState<keyof typeof COMMANDS>("login");
  const [notice, setNotice] = useState("");
  const storage = [3.2, 1.1, 0.4, 11.3];

  return (
    <div className="space-y-6">
      <section className="space-y-3">
        <h3 className="ds-heading">{copy.chips}</h3>
        <div className="flex flex-wrap items-center gap-2">
          {(
            [
              "CHANGED",
              "WAITING_AUTH",
              "EXTERNAL_CONSENT_REQUIRED",
              "BROWSER_ERROR",
              "RUNNING",
              "SKIPPED_NO_CHANGE",
            ] as const
          ).map((code) => {
            const status = describeScheduleStatus(code);
            return (
              <Status key={code} tone={status.tone}>
                <StatusIndicator />
                <StatusLabel>{status.label}</StatusLabel>
              </Status>
            );
          })}
        </div>
        <p className="ds-body">
          {copy.lastChecked}{" "}
          <RelativeTime date="2026-11-26T09:58:00+09:00" now={SAMPLE_NOW} timeZone={SAMPLE_ZONE} />{" "}
          · {copy.nextRun}{" "}
          <RelativeTime date="2026-11-27T09:00:00+09:00" now={SAMPLE_NOW} timeZone={SAMPLE_ZONE} />
        </p>
      </section>

      <div className="border-border grid gap-6 border-t pt-5 @2xl:grid-cols-2">
        <section className="min-w-0 space-y-3">
          <h3 className="ds-heading">{copy.attach}</h3>
          <Dropzone
            label={copy.attachLabel}
            accept={ACCEPT}
            maxFiles={3}
            maxSize={20 * 1024 * 1024}
            src={files}
            onDrop={(accepted) => {
              setFiles(accepted);
              setFileError("");
            }}
            onError={setFileError}
          >
            <DropzoneEmptyState />
            <DropzoneContent />
          </Dropzone>
          <p role="status" className="ds-body ds-status-danger min-h-5">
            {fileError ? `${copy.attachError}: ${fileError}` : ""}
          </p>
        </section>

        <section className="min-w-0 space-y-3">
          <h3 id={`${id}-scope`} className="ds-heading">
            {copy.scope}
          </h3>
          <Choicebox aria-labelledby={`${id}-scope`} value={scope} onValueChange={setScope}>
            <ChoiceboxItem value="input" id={`${id}-input`}>
              <ChoiceboxItemHeader>
                <ChoiceboxItemTitle>{copy.scopeInput}</ChoiceboxItemTitle>
                <ChoiceboxItemDescription>{copy.scopeInputDetail}</ChoiceboxItemDescription>
              </ChoiceboxItemHeader>
              <ChoiceboxIndicator />
            </ChoiceboxItem>
            <ChoiceboxItem value="recent" id={`${id}-recent`}>
              <ChoiceboxItemHeader>
                <ChoiceboxItemTitle>{copy.scopeRecent}</ChoiceboxItemTitle>
                <ChoiceboxItemDescription>{copy.scopeRecentDetail}</ChoiceboxItemDescription>
              </ChoiceboxItemHeader>
              <ChoiceboxIndicator />
            </ChoiceboxItem>
          </Choicebox>
        </section>
      </div>

      <div className="border-border grid gap-6 border-t pt-5 @2xl:grid-cols-2">
        <section className="min-w-0 space-y-3">
          <h3 className="ds-heading">{copy.command}</h3>
          <Banner tone="danger" inset role="alert">
            <BannerIcon icon={CircleAlert} tone="danger" />
            <BannerTitle>{copy.runnerBanner}</BannerTitle>
            <BannerAction onClick={() => setNotice(copy.rechecked)}>{copy.recheck}</BannerAction>
            <BannerClose />
          </Banner>
          <Snippet
            value={command}
            onValueChange={(value) => setCommand(value as keyof typeof COMMANDS)}
          >
            <SnippetHeader>
              <SnippetTabsList>
                <SnippetTabsTrigger value="login">{copy.commandLogin}</SnippetTabsTrigger>
                <SnippetTabsTrigger value="check">{copy.commandCheck}</SnippetTabsTrigger>
              </SnippetTabsList>
              <SnippetCopyButton value={COMMANDS[command]} />
            </SnippetHeader>
            <SnippetTabsContent value="login">{COMMANDS.login}</SnippetTabsContent>
            <SnippetTabsContent value="check">{COMMANDS.check}</SnippetTabsContent>
          </Snippet>
          <p role="status" className="ds-body min-h-5">
            {notice}
          </p>
        </section>

        <section className="min-w-0 space-y-3">
          <h3 className="ds-heading">{copy.storage}</h3>
          <PartitionBar
            label={copy.storageSpoken}
            segments={storage.map((value, index) => ({
              value,
              variant: (["strong", "medium", "light", "free"] as const)[index],
              title: copy.storageParts[index],
              valueLabel: `${value} GB`,
            }))}
          />
        </section>
      </div>

      <section className="border-border space-y-3 border-t pt-5">
        <h3 className="ds-heading">{copy.empty}</h3>
        <div className="ds-surface">
          <EmptyState
            icon={CalendarClock}
            title={copy.emptyTitle}
            description={copy.emptyBody}
            primaryAction={{
              label: copy.emptyPrimary,
              onClick: () => setNotice(copy.emptyPrimary),
            }}
            secondaryAction={{
              label: copy.emptySecondary,
              onClick: () => setNotice(copy.emptySecondary),
            }}
          />
        </div>
      </section>
    </div>
  );
}
