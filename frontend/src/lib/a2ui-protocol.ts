import { workspaceFileQuery } from "./workspace-query";

// Keep these catalog IDs in sync with the backend.
export const BASIC_CATALOG_ID = "https://a2ui.org/specification/v1_0/catalogs/basic/catalog.json";
export const OFFICE_CATALOG_ID = "https://agent-kit.local/catalogs/office/v1/catalog.json";

// The backend enables show_ui only when the client declares capabilities.
export const A2UI_RENDERER_CAPABILITIES = {
  "1.0": { supportedCatalogIds: [BASIC_CATALOG_ID, OFFICE_CATALOG_ID] },
} as const;

export type A2uiWireMessage = Record<string, unknown> & { version: string };

export interface A2uiToolResult {
  text: string;
  messages: A2uiWireMessage[];
}

export const UI_TOOL_NAMES: ReadonlySet<string> = new Set(["show_ui", "show_document", "diagram"]);

const parseCache = new Map<string, A2uiToolResult | null>();

// Only allowlisted tool results become UI; document text must remain text.
export function uiFromToolCall(toolName: string, result: unknown): A2uiToolResult | null {
  if (!UI_TOOL_NAMES.has(toolName)) return null;
  if (typeof result !== "string") return parseA2uiToolResult(result);
  if (parseCache.has(result)) return parseCache.get(result) ?? null;
  const parsed = parseA2uiToolResult(result);
  if (parseCache.size > 200) parseCache.clear();
  parseCache.set(result, parsed);
  return parsed;
}

export function parseA2uiToolResult(result: unknown): A2uiToolResult | null {
  let value: unknown = result;
  if (typeof value === "string") {
    const trimmed = value.trimStart();
    if (!trimmed.startsWith("{") || !trimmed.includes('"a2ui"')) return null;
    try {
      value = JSON.parse(trimmed);
    } catch {
      return null;
    }
  }
  if (!value || typeof value !== "object") return null;
  const { text, a2ui } = value as { text?: unknown; a2ui?: unknown };
  if (!Array.isArray(a2ui) || a2ui.length === 0) return null;
  const messages = a2ui.filter(
    (m): m is A2uiWireMessage =>
      !!m && typeof m === "object" && typeof (m as { version?: unknown }).version === "string",
  );
  if (messages.length === 0) return null;
  return { text: typeof text === "string" ? text : "", messages };
}

export interface A2uiAction {
  name: string;
  surfaceId: string;
  sourceComponentId?: string;
  timestamp?: string;
  context?: Record<string, unknown>;
  userMessage?: string;
}

// Show every field submitted in the user's name.
export function describeA2uiAction(action: A2uiAction): string {
  const label = action.userMessage?.trim()
    ? action.userMessage.trim()
    : (() => {
        const words = action.name.replace(/[_-]+/g, " ").trim();
        return words ? words.charAt(0).toUpperCase() + words.slice(1) : "Action";
      })();
  const context = Object.entries(action.context ?? {}).map(
    ([key, value]) => `· ${key}: ${typeof value === "string" ? value : JSON.stringify(value)}`,
  );
  return [label, ...context].join("\n");
}

const MEDIA_KINDS: Record<string, string> = {
  Image: "image",
  Video: "video",
  AudioPlayer: "audio",
};

function mediaUrlAllowed(url: unknown, kind: string): boolean {
  if (typeof url !== "string") return false;
  return url.startsWith(`data:${kind}/`) || (url.startsWith("/") && !url.startsWith("//"));
}

function callsOpenUrl(value: unknown): boolean {
  if (Array.isArray(value)) return value.some(callsOpenUrl);
  if (value && typeof value === "object") {
    const record = value as Record<string, unknown>;
    if (record["@call"] === "openUrl") return true;
    return Object.values(record).some(callsOpenUrl);
  }
  return false;
}

// Recheck persisted surfaces against the client-side UI policy before rendering.
export function sanitizeA2uiMessages(messages: A2uiWireMessage[]): A2uiWireMessage[] | null {
  if (callsOpenUrl(messages)) return null;
  return messages.map((message) => {
    const next = structuredClone(message) as Record<string, unknown>;
    for (const key of ["createSurface", "updateComponents"]) {
      const body = next[key] as { components?: unknown } | undefined;
      if (!body || !Array.isArray(body.components)) continue;
      for (const component of body.components as Record<string, unknown>[]) {
        if (!component || typeof component !== "object") continue;
        const kind = MEDIA_KINDS[String(component.component)];
        if (kind) {
          for (const prop of ["url", "posterUrl"]) {
            if (prop in component && !mediaUrlAllowed(component[prop], kind)) component[prop] = "";
          }
        }
        if (component.component === "TextField" && component.variant === "obscured") {
          component.variant = "shortText";
        }
      }
    }
    return next as A2uiWireMessage;
  });
}

export function workspaceFileUrl(
  conversationId: string,
  file: string,
  section?: "files" | "downloads",
  dir?: string,
): string {
  const base = `/api/conversations/${encodeURIComponent(conversationId)}/workspace/${encodeURIComponent(file)}`;
  return base + workspaceFileQuery(section, dir);
}

export function workspacePreviewUrl(
  conversationId: string,
  file: string,
  section?: "files" | "downloads",
  dir?: string,
): string {
  const base = `/api/conversations/${encodeURIComponent(conversationId)}/workspace/${encodeURIComponent(file)}/preview`;
  return base + workspaceFileQuery(section, dir);
}
