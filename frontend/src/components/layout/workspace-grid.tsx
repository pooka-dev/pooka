"use client";

import { createContext, useContext } from "react";

export const WorkspaceGridHost = createContext<HTMLElement | null>(null);

export function useWorkspaceGridHost() {
  return useContext(WorkspaceGridHost);
}
