interface ArtifactDesktopBridge {
  haltArtifactFrame?: (name: string) => Promise<boolean>;
  onArtifactEscape?: (listener: () => void) => () => void;
}

function bridge(): ArtifactDesktopBridge | undefined {
  if (typeof window === "undefined") return undefined;
  return (window as unknown as { agentKitDesktop?: ArtifactDesktopBridge }).agentKitDesktop;
}

/** Asks the desktop app to end a stuck artifact frame's own process. No-op in a browser. */
export function haltArtifactFrame(name: string): void {
  void bridge()?.haltArtifactFrame?.(name).catch(() => false);
}

/** The desktop app reports F6 here even when an artifact swallows the key. */
export function onArtifactEscape(listener: () => void): () => void {
  return bridge()?.onArtifactEscape?.(listener) ?? (() => undefined);
}
