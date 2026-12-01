"use client";

/**
 * Renders the A2UI messages of one tool result as native UI.
 *
 * Each `show_ui` / `show_document` / `diagram` call creates its own surface, so every
 * result gets its own MessageProcessor — surfaces from different turns never
 * interfere, and a reloaded conversation renders exactly what was shown live.
 *
 * Browser-only: the basic catalog registers custom elements. Import through
 * `./index.ts` (next/dynamic, ssr: false).
 */

import { useWorkspaceText } from "@/lib/workspace-copy";
import {
  Component,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ErrorInfo,
  type ReactNode,
} from "react";
import { A2uiSurface, MarkdownComponentContext, type ReactCatalogComponent } from "@a2ui/react";
import { MessageProcessor, type SurfaceModel } from "@a2ui/web_core";
import { basicCatalog, injectBasicCatalogStyles } from "@a2ui/web_core/catalogs/basic/v1";
import { MarkdownContent } from "@/components/chat/markdown-content";
import { sanitizeA2uiMessages, type A2uiAction, type A2uiWireMessage } from "@/lib/a2ui-protocol";
import { useA2uiHost } from "./a2ui-context";
import { officeCatalog } from "./office-catalog";

let stylesInjected = false;
function ensureStyles() {
  if (stylesInjected || typeof document === "undefined") return;
  stylesInjected = true;
  try {
    // Adopts the basic catalog's constructable stylesheet (theme variables).
    injectBasicCatalogStyles(document);
  } catch (e) {
    // Environments without constructable stylesheets (jsdom) render unstyled.
    console.warn("A2UI basic catalog styles unavailable", e);
  }
}

function SurfaceMarkdown({ markdown }: { markdown: string }) {
  return <MarkdownContent content={markdown} />;
}

class SurfaceErrorBoundary extends Component<{ children: ReactNode }, { error: Error | null }> {
  state = { error: null as Error | null };

  static getDerivedStateFromError(error: Error) {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("A2UI surface failed to render", error, info.componentStack);
  }

  render() {
    if (this.state.error) {
      return (
        <p className="text-destructive rounded-lg border px-3 py-2 text-xs">
          This UI could not be displayed: {this.state.error.message}
        </p>
      );
    }
    return this.props.children;
  }
}

export interface A2uiSurfacesProps {
  messages: A2uiWireMessage[];
}

export default function A2uiSurfaces({ messages }: A2uiSurfacesProps) {
  const ui = useWorkspaceText();
  const host = useA2uiHost();

  // The action handler reads the latest host through a ref, so the processor
  // (and the rendered surface state) survives `busy` flipping between turns.
  const hostRef = useRef(host);
  useEffect(() => {
    hostRef.current = host;
  }, [host]);

  // Parents re-parse tool results on every render, so `messages` is a new
  // array each time. Key the processor by content: a surface is created once,
  // and re-renders never replay `createSurface` ("Surface … already exists").
  const payloadKey = useMemo(() => JSON.stringify(messages), [messages]);

  const { processor, error } = useMemo(() => {
    ensureStyles();
    const p = new MessageProcessor<ReactCatalogComponent>(
      [basicCatalog as never, officeCatalog as never],
      (action) => {
        const { onAction, busy } = hostRef.current;
        if (!onAction || busy) return;
        onAction(action as unknown as A2uiAction);
      },
    );
    const safe = sanitizeA2uiMessages(JSON.parse(payloadKey) as A2uiWireMessage[]);
    if (safe === null) {
      return { processor: p, error: "it tries to open external links." };
    }
    try {
      p.processMessages(safe as never);
      return { processor: p, error: null };
    } catch (e) {
      return { processor: p, error: e instanceof Error ? e.message : String(e) };
    }
  }, [payloadKey]);

  const [surfaces, setSurfaces] = useState<SurfaceModel<ReactCatalogComponent>[]>(() =>
    Array.from(processor.model.surfacesMap.values()),
  );

  useEffect(() => {
    const sync = () => setSurfaces(Array.from(processor.model.surfacesMap.values()));
    sync();
    const created = processor.onSurfaceCreated(sync);
    const deleted = processor.onSurfaceDeleted(sync);
    return () => {
      created.unsubscribe();
      deleted.unsubscribe();
    };
  }, [processor]);

  // No dispose() on unmount: StrictMode's simulated unmount would dispose the
  // memoized processor while it is still in use. An unreferenced processor
  // is garbage-collected with its surfaces.

  if (error) {
    return (
      <p className="text-destructive rounded-lg border px-3 py-2 text-xs">
        {ui("This UI could not be displayed:")} {error}
      </p>
    );
  }

  return (
    <SurfaceErrorBoundary>
      <MarkdownComponentContext.Provider value={SurfaceMarkdown}>
        {/* Labelled and framed so agent-built UI cannot pass for the app's own. */}
        <div className="border-foreground/15 rounded-xl border border-dashed p-2">
          <div className="text-muted-foreground mb-1.5 px-1 font-mono text-[10px] tracking-wider uppercase">
            {ui("Built by the assistant")}
          </div>
          <div
            className="a2ui-host text-chat-content space-y-3 data-[busy=true]:pointer-events-none data-[busy=true]:opacity-60"
            data-busy={host.busy ? "true" : "false"}
            data-testid="a2ui-surfaces"
          >
            {surfaces.map((surface) => (
              <A2uiSurface key={surface.id} surface={surface} />
            ))}
          </div>
        </div>
      </MarkdownComponentContext.Provider>
    </SurfaceErrorBoundary>
  );
}
