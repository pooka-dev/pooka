"use client";

import { createContext, useContext, useMemo } from "react";
import type { Locale } from "./workspace-locale";
import { workspaceText, type Value, type WorkspaceText } from "./workspace-text";

export { workspaceText, type WorkspaceText };

const WorkspaceCopy = createContext<Locale>("ko");
export const WorkspaceCopyProvider = WorkspaceCopy.Provider;

export function useWorkspaceLanguage() {
  return useContext(WorkspaceCopy);
}

export function useWorkspaceText(): WorkspaceText {
  const locale = useWorkspaceLanguage();
  return useMemo(() => Object.assign(
    (key: string, values?: readonly Value[]) => workspaceText(locale, key, values),
    { locale },
  ), [locale]);
}
