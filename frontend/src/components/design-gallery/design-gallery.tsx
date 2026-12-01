"use client";

import { NextIntlClientProvider, useLocale, useTranslations } from "next-intl";
import { RotateCcw } from "lucide-react";
import { useEffect, useState } from "react";

import { Button, TooltipProvider } from "@/components/ui";
import { ChatStory, ConsentStory } from "./chat-stories";
import { ControlsStory } from "./controls-story";
import { FlowStory } from "./flow-story";
import { FoundationStory } from "./foundation-story";
import { galleryMessages } from "./gallery-messages";
import {
  GalleryToolbar,
  type GalleryLocale,
  type GalleryTheme,
  type PreviewWidth,
} from "./gallery-toolbar";
import { DayStory, PartsStory } from "./schedule-stories";
import { SystemStory } from "./system-story";
import { DocumentStory, ScheduleStory } from "./work-stories";
import { WorkspaceStory } from "./workspace-story";

const stories = {
  tokens: FoundationStory,
  controls: ControlsStory,
  system: SystemStory,
  workspace: WorkspaceStory,
  flow: FlowStory,
  chat: ChatStory,
  consent: ConsentStory,
  document: DocumentStory,
  schedule: ScheduleStory,
  day: DayStory,
  parts: PartsStory,
};

type StoryId = keyof typeof stories;
const groups: { label: "foundations" | "workflows"; ids: StoryId[] }[] = [
  { label: "foundations", ids: ["tokens", "controls", "system"] },
  { label: "workflows", ids: ["workspace", "flow", "chat", "consent", "document", "schedule", "day", "parts"] },
];
/** Window-size prototypes measure their own frame, so they get the full page width. */
const fullWidthStories = new Set<StoryId>(["flow"]);

function getStory() {
  const id = window.location.hash.slice(1);
  return Object.hasOwn(stories, id) ? (id as StoryId) : "tokens";
}

function useGalleryStory() {
  const [story, setStory] = useState<StoryId>("tokens");
  useEffect(() => {
    const update = () => setStory(getStory());
    update();
    window.addEventListener("hashchange", update);
    return () => window.removeEventListener("hashchange", update);
  }, []);
  return story;
}

export function DesignGallery() {
  const [locale, setLocale] = useState<GalleryLocale>("ko");
  useEffect(() => {
    const html = document.documentElement;
    const previous = html.lang;
    html.lang = locale;
    return () => {
      html.lang = previous;
    };
  }, [locale]);

  return (
    <NextIntlClientProvider
      locale={locale}
      messages={galleryMessages[locale]}
      timeZone="Asia/Seoul"
    >
      <TooltipProvider>
        <Gallery onLocaleChange={setLocale} />
      </TooltipProvider>
    </NextIntlClientProvider>
  );
}

function Gallery({ onLocaleChange }: { onLocaleChange: (locale: GalleryLocale) => void }) {
  const locale = useLocale() === "ko" ? "ko" : "en";
  const t = useTranslations("gallery");
  const story = useGalleryStory();
  const [theme, setTheme] = useState<GalleryTheme>("light");
  const [width, setWidth] = useState<PreviewWidth>("auto");
  const [revision, setRevision] = useState(0);
  const Story = stories[story];
  const fullWidth = fullWidthStories.has(story);
  const pageWidth = fullWidth ? "max-w-none" : "max-w-[88rem]";

  return (
    <div data-design-gallery data-gallery-theme={theme} lang={locale} className="min-h-dvh">
      <a
        href="#main"
        className="skip-link ds-control-text font-body font-medium normal-case"
        onClick={(event) => {
          event.preventDefault();
          document.getElementById("main")?.focus();
        }}
      >
        {t("skip")}
      </a>
      <header className="border-border bg-card border-b">
        <div className={`mx-auto flex ${pageWidth} flex-wrap items-center justify-between gap-x-6 gap-y-3 px-4 py-4 sm:px-6`}>
          <div className="min-w-0">
            <h1 className="ds-title">{t("title")}</h1>
            <p className="ds-meta mt-1">{t("fixtures")}</p>
          </div>
          <GalleryToolbar
            locale={locale}
            theme={theme}
            width={fullWidth ? null : width}
            onLocaleChange={onLocaleChange}
            onThemeChange={setTheme}
            onWidthChange={setWidth}
          />
        </div>
      </header>
      <div className={`mx-auto grid ${pageWidth} min-w-0 lg:grid-cols-[13rem_minmax(0,1fr)]`}>
        <StoryNavigation story={story} />
        <main id="main" tabIndex={-1} className="min-w-0 px-3 pb-8 sm:px-6">
          <div className={`mx-auto flex ${fullWidth ? "max-w-none" : "max-w-[56rem]"} flex-wrap items-center justify-between gap-2 py-4`}>
            <h2 className="ds-title">{t(`${story}.title`)}</h2>
            <Button
              type="button"
              size="sm"
              variant="ghost"
              className="ds-control-box pl-2.5"
              onClick={() => setRevision((n) => n + 1)}
            >
              <RotateCcw aria-hidden />
              {t("reset")}
            </Button>
          </div>
          <section
            aria-label={t("preview")}
            data-preview-width={fullWidth ? "full" : width}
            className="bg-card border-border @container mx-auto min-w-0 rounded-lg border px-3 py-4 @sm:px-4"
            style={{ maxInlineSize: fullWidth ? "none" : width === "auto" ? "56rem" : `${width}px` }}
          >
            <Story key={`${story}:${revision}`} locale={locale} />
          </section>
        </main>
      </div>
    </div>
  );
}

function StoryNavigation({ story }: { story: StoryId }) {
  const t = useTranslations("gallery");
  return (
    <nav
      aria-label={t("navigation")}
      className="border-border bg-card grid gap-3 border-b p-3 sm:grid-cols-[1fr_2fr] sm:px-6 lg:block lg:space-y-5 lg:border-r lg:border-b-0 lg:px-4 lg:py-5"
    >
      {groups.map(({ label, ids }) => (
        <div key={label} className="min-w-0">
          <p className="ds-meta mb-1 font-medium">{t(label)}</p>
          <ul className="grid grid-cols-2 gap-1 lg:grid-cols-1">
            {ids.map((id) => (
              <li key={id} className="min-w-0">
                <a
                  href={`#${id}`}
                  aria-current={story === id ? "location" : undefined}
                  className="ds-control-text hover:bg-accent aria-[current=location]:bg-secondary block min-h-8 rounded-md px-2 py-2 aria-[current=location]:font-semibold"
                >
                  {t(`${id}.title`)}
                  <span className="ds-meta hidden font-normal lg:block">{t(`${id}.detail`)}</span>
                </a>
              </li>
            ))}
          </ul>
        </div>
      ))}
    </nav>
  );
}
