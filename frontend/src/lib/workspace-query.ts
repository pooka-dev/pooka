const UNSAFE_CHARS = /[\u0000-\u001f\u007f\\]/;

/** A sub-folder under a chat workspace section, or null when it could leave that section. */
export function safeWorkspaceDir(dir: string | null | undefined): string | null {
  if (!dir || dir.length > 512 || UNSAFE_CHARS.test(dir)) return null;
  const parts = dir.split("/");
  if (parts.some((part) => part === "" || part === "." || part === ".." || part.startsWith("."))) {
    return null;
  }
  return dir;
}

/** The `?section=…&dir=…` query for a chat workspace file. An unsafe dir is kept so the request fails. */
export function workspaceFileQuery(
  section: string | null | undefined,
  dir?: string | null,
): string {
  const params = new URLSearchParams();
  if (section === "files" || section === "downloads") params.set("section", section);
  if (dir) params.set("dir", dir);
  const query = params.toString();
  return query ? `?${query}` : "";
}

/**
 * The backend query for a proxied workspace file request, or null when its `dir` is unsafe or
 * comes without a section: such a request must fail rather than open a same-named top-level file.
 */
export function backendWorkspaceQuery(search: URLSearchParams): string | null {
  const section = search.get("section");
  const dir = search.get("dir");
  if (!dir) return workspaceFileQuery(section);
  if ((section !== "files" && section !== "downloads") || !safeWorkspaceDir(dir)) return null;
  return workspaceFileQuery(section, dir);
}
