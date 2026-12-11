interface DesktopFolderBridge {
  chooseFolder?: (defaultPath?: string) => Promise<{ cancelled: boolean; path?: string }>;
  openFolder?: (targetPath: string) => Promise<{ ok: boolean; error?: string }>;
}

function bridge(): DesktopFolderBridge | undefined {
  if (typeof window === "undefined") return undefined;
  return (window as unknown as { agentKitDesktop?: DesktopFolderBridge }).agentKitDesktop;
}

export function hasDesktopFolderBridge(): boolean {
  const api = bridge();
  return typeof api?.chooseFolder === "function" && typeof api?.openFolder === "function";
}

export async function chooseDesktopFolder(defaultPath?: string): Promise<string | null> {
  const api = bridge();
  if (typeof api?.chooseFolder === "function") {
    const res = await api.chooseFolder(defaultPath);
    if (res.cancelled || !res.path) return null;
    return res.path;
  }
  return null;
}

export async function openDesktopFolder(targetPath: string): Promise<boolean> {
  const api = bridge();
  if (typeof api?.openFolder === "function") {
    const res = await api.openFolder(targetPath);
    return res.ok;
  }
  return false;
}
