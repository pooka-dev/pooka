/** Adds the per-launch credential only on the server and only to its managed backend. */
export function desktopBackendFetch(input: string | URL, init?: RequestInit): Promise<Response> {
  const token = process.env.AGENT_KIT_SESSION;
  if (!token) return fetch(input, init);
  if (new URL(input).origin !== process.env.BACKEND_URL) {
    throw new Error("Unexpected desktop service origin");
  }
  const headers = new Headers(init?.headers);
  headers.set("x-agent-kit-session", token);
  return fetch(input, { ...init, headers, redirect: "error" });
}
