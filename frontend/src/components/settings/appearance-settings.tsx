"use client";

import { useTranslations } from "next-intl";
import { ThemeToggle } from "@/components/theme";
import { Button } from "@/components/ui/button";
import {
  workspaceViewDefaults as defaults,
  workspaceViewOptions as options,
  useWorkspaceViewStore,
} from "@/stores/workspace-view-store";
import { AppearanceChoice } from "./appearance-choice";
import { SectionCard } from "./settings-section";

const interfaceDefaults = { theme: defaults.theme, uiScale: defaults.uiScale };
const chatDefaults = {
  chatFont: defaults.chatFont,
  chatSize: defaults.chatSize,
  readingWidth: defaults.readingWidth,
};
const listDefaults = { roomWidth: defaults.roomWidth, density: defaults.density };

export function AppearanceSettings() {
  const t = useTranslations("appearance");
  const view = useWorkspaceViewStore();
  const { ready, setView } = view;
  const reset = (values: Parameters<typeof setView>[0], label: string) => (
    <Button
      type="button"
      size="compact"
      variant="ghost"
      className="pointer-coarse:min-h-11"
      disabled={
        !ready ||
        Object.entries(values).every(([key, value]) => view[key as keyof typeof values] === value)
      }
      onClick={() => setView(values)}
    >
      {label}
    </Button>
  );

  return (
    <div className="grid min-w-0 gap-4">
      <p className="text-meta text-muted-foreground">{t("appliesLocally")}</p>
      {view.error && (
        <div className="text-body rounded-card border-status-danger/30 bg-status-danger/10 flex flex-wrap items-center justify-between gap-2 border p-3">
          <p role="status" className="text-status-danger">
            {t("saveError")}
          </p>
          <Button type="button" variant="outline" size="compact" onClick={view.retrySave}>
            {t("retrySave")}
          </Button>
        </div>
      )}
      <SectionCard
        title={t("interface.title")}
        action={reset(interfaceDefaults, t("interface.reset"))}
      >
        <div className="grid gap-3">
          <div>
            <p className="text-body mb-1.5 font-medium">{t("scheme")}</p>
            <ThemeToggle variant="options" />
          </div>
          <AppearanceChoice
            label={t("interface.scale")}
            choices={options.uiScale}
            current={view.uiScale}
            text={(scale) => t("interface.scaleValue", { value: scale })}
            onChange={(uiScale) => setView({ uiScale })}
            disabled={!ready}
          />
        </div>
      </SectionCard>
      <SectionCard
        title={t("chat.title")}
        description={t("chat.description")}
        action={reset(chatDefaults, t("chat.reset"))}
      >
        <div className="grid gap-3">
          <AppearanceChoice
            label={t("chat.font")}
            choices={options.chatFont}
            current={view.chatFont}
            text={(font) => t(`chat.${font}`)}
            onChange={(chatFont) => setView({ chatFont })}
            disabled={!ready}
          />
          <AppearanceChoice
            label={t("chat.size")}
            choices={options.chatSize}
            current={view.chatSize}
            text={(size) => t("chat.sizeValue", { value: size })}
            onChange={(chatSize) => setView({ chatSize })}
            disabled={!ready}
          />
          <AppearanceChoice
            label={t("workspaceLayout.reading")}
            choices={options.readingWidth}
            current={view.readingWidth}
            text={(width) => t(`workspaceLayout.${width}`)}
            onChange={(readingWidth) => setView({ readingWidth })}
            disabled={!ready}
          />
          <div className="bg-muted rounded-card min-w-0 space-y-1.5 p-3">
            <p className="text-meta text-muted-foreground">{t("chat.preview")}</p>
            <p className="text-chat-content wrap-anywhere">
              <span lang="ko">거래처 공지에서 바뀐 납기일을 확인했습니다.</span>
            </p>
            <p className="text-chat-content wrap-anywhere">
              <span lang="ko">11월_거래처-ACME_최종-v12.xlsx</span> ·{" "}
              <code className="font-mono">C14 = 12</code>
            </p>
          </div>
        </div>
      </SectionCard>
      <SectionCard
        title={t("workspaceLayout.title")}
        description={t("workspaceLayout.description")}
        action={reset(listDefaults, t("workspaceLayout.reset"))}
      >
        <div className="grid gap-3">
          <AppearanceChoice
            label={t("workspaceLayout.width")}
            choices={options.roomWidth}
            current={view.roomWidth}
            text={(width) => t(`workspaceLayout.${width}`)}
            onChange={(roomWidth) => setView({ roomWidth })}
            disabled={!ready}
          />
          <AppearanceChoice
            label={t("workspaceLayout.density")}
            choices={options.density}
            current={view.density}
            text={(density) => t(`workspaceLayout.${density}`)}
            onChange={(density) => setView({ density })}
            disabled={!ready}
          />
        </div>
      </SectionCard>
    </div>
  );
}
