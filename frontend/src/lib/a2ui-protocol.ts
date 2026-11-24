/**
 * A2UI wire helpers that are safe to import anywhere (no renderer, no DOM).
 *
 * The renderer itself (`@a2ui/react` + the basic catalog web components) only
 * loads in the browser — see `components/a2ui/`.
 */

/** Catalog ids this client renders. Must match the backend (`app/agents/a2ui.py`). */
export const BASIC_CATALOG_ID = "https://a2ui.org/specification/v1_0/catalogs/basic/catalog.json";
export const OFFICE_CATALOG_ID = "https://agent-kit.local/catalogs/office/v1/catalog.json";

/**
 * Renderer capabilities sent with every chat turn. The backend negotiates an
 * A2UI processor from them; without them the agent gets no `show_ui` tool.
 * Same shape as `MessageProcessor.getRendererCapabilities({versions: ["1.0"]})`.
 */
export const A2UI_RENDERER_CAPABILITIES = {
  "1.0": { supportedCatalogIds: [BASIC_CATALOG_ID, OFFICE_CATALOG_ID] },
} as const;

/** An A2UI v1.0 agent-to-renderer message (validated by the backend). */
export type A2uiWireMessage = Record<string, unknown> & { version: string };

export interface A2uiToolResult {
  /** The confirmation the model saw. */
  text: string;
  /** Validated A2UI messages to render. */
  messages: A2uiWireMessage[];
}

/**
 * Tool results that carry UI look like `{"text": "...", "a2ui": [...]}` — the
 * backend packs them in `AgentSession._stream_tool_events`. Anything else
 * (plain strings, other JSON) returns null.
 */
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

/** What a button/form on a surface sends back (subset of web_core's ActionPayload). */
export interface A2uiAction {
  name: string;
  surfaceId: string;
  sourceComponentId?: string;
  timestamp?: string;
  context?: Record<string, unknown>;
  userMessage?: string;
}

/** The text shown in the user's bubble for an action. */
export function describeA2uiAction(action: A2uiAction): string {
  if (action.userMessage?.trim()) return action.userMessage.trim();
  const label = action.name.replace(/[_-]+/g, " ").trim();
  return label ? label.charAt(0).toUpperCase() + label.slice(1) : "Action";
}

/** Workspace file URLs (Next.js proxies → backend `/api/v1/conversations/{id}/workspace`). */
export function workspaceFileUrl(conversationId: string, file: string): string {
  return `/api/conversations/${encodeURIComponent(conversationId)}/workspace/${encodeURIComponent(file)}`;
}

export function workspacePreviewUrl(conversationId: string, file: string): string {
  return `${workspaceFileUrl(conversationId, file)}/preview`;
}
