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

/** Tools whose results the backend validated as A2UI. Nothing else renders as UI. */
export const UI_TOOL_NAMES: ReadonlySet<string> = new Set(["show_ui", "show_document", "diagram"]);

const parseCache = new Map<string, A2uiToolResult | null>();

/**
 * The UI carried by a tool call's result, or null. Only `show_ui` / `show_document` /
 * `diagram` results count — any other tool's output that merely looks
 * like A2UI (e.g. text read from a document) stays text. Parsed results are
 * cached per result string, since messages re-render on every streamed token.
 */
export function uiFromToolCall(toolName: string, result: unknown): A2uiToolResult | null {
  if (!UI_TOOL_NAMES.has(toolName)) return null;
  if (typeof result !== "string") return parseA2uiToolResult(result);
  if (parseCache.has(result)) return parseCache.get(result) ?? null;
  const parsed = parseA2uiToolResult(result);
  if (parseCache.size > 200) parseCache.clear();
  parseCache.set(result, parsed);
  return parsed;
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

/**
 * The text shown in the user's bubble for an action: the label plus every
 * value the action sends, so nothing reaches the model in the user's name
 * that the user cannot see.
 */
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

/**
 * Client-side copy of the backend's UI policy (`check_ui_policy`), for
 * persisted results and defence in depth: remote or data-bound media URLs are
 * blanked, password fields become plain text fields, and a payload that calls
 * openUrl is refused. Returns the cleaned messages, or null when refused.
 */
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

/** Workspace file URLs (Next.js proxies → backend `/api/v1/conversations/{id}/workspace`). */
export function workspaceFileUrl(conversationId: string, file: string): string {
  return `/api/conversations/${encodeURIComponent(conversationId)}/workspace/${encodeURIComponent(file)}`;
}

export function workspacePreviewUrl(conversationId: string, file: string): string {
  return `${workspaceFileUrl(conversationId, file)}/preview`;
}
