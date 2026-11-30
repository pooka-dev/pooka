"use client";

import { createContext, useContext } from "react";
import type { A2uiAction } from "@/lib/a2ui-protocol";

export interface A2uiHostValue {
  /** Conversation whose workspace `OfficeDocument` reads files from. */
  conversationId: string | null;
  officeInPanel?: boolean;
  /** Send a surface action back to the agent. Absent in read-only views (shared links). */
  onAction?: (action: A2uiAction) => void;
  /** True while the agent is busy — actions are disabled meanwhile. */
  busy?: boolean;
}

const A2uiHostContext = createContext<A2uiHostValue>({ conversationId: null });

export const A2uiHostProvider = A2uiHostContext.Provider;

export function useA2uiHost(): A2uiHostValue {
  return useContext(A2uiHostContext);
}
