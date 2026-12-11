import { describe, expect, it } from "vitest";
import { workbenchBackendPath } from "./workbench-routes";

const id = "ded1c777-dfe9-44c8-9198-90d437ef4189";
describe("authenticated workbench forwarding", () => {
  it("allows documented operations in one room", () => {
    expect(
      workbenchBackendPath("POST", ["conversations", id, "documents", "runs", id, "approve"]),
    ).toContain("/documents/runs/");
    expect(workbenchBackendPath("GET", ["runtime", "rooms", id, "cli-chat"])).toContain(
      "/cli-chat",
    );
    expect(workbenchBackendPath("GET", ["runtime", "rooms", id, "cli-runs", id, "events"])).toBe(
      `/api/v1/runtime/rooms/${id}/cli-runs/${id}/events`,
    );
  });
  it("reads document tool status and masks a settings sample with one method each", () => {
    expect(workbenchBackendPath("GET", ["runtime", "document-tools"])).toBe("/api/v1/runtime/document-tools");
    expect(workbenchBackendPath("POST", ["runtime", "document-tools"])).toBeUndefined();
    expect(workbenchBackendPath("POST", ["runtime", "masking-preview"])).toBe("/api/v1/runtime/masking-preview");
    expect(workbenchBackendPath("GET", ["runtime", "masking-preview"])).toBeUndefined();
  });
  it("allows room CLI preference updates without opening another operation", () => {
    const path = ["runtime", "rooms", id, "cli-preferences"];
    expect(workbenchBackendPath("PUT", path)).toBe(`/api/v1/runtime/rooms/${id}/cli-preferences`);
    expect(workbenchBackendPath("GET", path)).toBeUndefined();
    expect(workbenchBackendPath("POST", path)).toBeUndefined();
    expect(
      workbenchBackendPath("PUT", ["runtime", "rooms", "room", "cli-preferences"]),
    ).toBeUndefined();
  });
  it("lets the app connect and disconnect only the supported CLI accounts", () => {
    for (const engine of ["codex", "claude", "agy"]) {
      const terminal = ["runtime", "cli-accounts", engine, "terminal"];
      expect(workbenchBackendPath("POST", terminal)).toBe("/api/v1/" + terminal.join("/"));
      const login = ["runtime", "cli-accounts", engine, "login"];
      for (const method of ["GET", "POST", "DELETE"]) {
        expect(workbenchBackendPath(method, login)).toBe("/api/v1/" + login.join("/"));
      }
      const account = ["runtime", "cli-accounts", engine];
      expect(workbenchBackendPath("DELETE", account)).toBe("/api/v1/" + account.join("/"));
      expect(workbenchBackendPath("POST", account)).toBeUndefined();
    }
    expect(workbenchBackendPath("POST", ["runtime", "cli-accounts", "gemini", "login"])).toBeUndefined();
    expect(workbenchBackendPath("POST", ["runtime", "cli-accounts", "claude", "login", "code"])).toBe(
      "/api/v1/runtime/cli-accounts/claude/login/code",
    );
    expect(workbenchBackendPath("POST", ["runtime", "cli-accounts", "codex", "login", "code"])).toBeUndefined();
  });
  it("lets the app choose and import the browser profile and answer a sign-in wait", () => {
    expect(workbenchBackendPath("GET", ["runtime", "browser-profiles"])).toBe("/api/v1/runtime/browser-profiles");
    expect(workbenchBackendPath("PUT", ["runtime", "browser-profile"])).toBe("/api/v1/runtime/browser-profile");
    expect(workbenchBackendPath("POST", ["runtime", "browser-profiles", "import"])).toBe(
      "/api/v1/runtime/browser-profiles/import",
    );
    expect(workbenchBackendPath("DELETE", ["runtime", "browser-profiles"])).toBeUndefined();
    const id = "00000000-0000-4000-8000-000000000001";
    const login = ["runtime", "rooms", id, "cli-runs", id, "page-logins"];
    expect(workbenchBackendPath("POST", login)).toBe("/api/v1/" + login.join("/"));
  });
  it("lets the runtime settings manage added runner accounts, usage, installers and default models", () => {
    const api = (path: string) => "/api/v1/" + path;
    for (const engine of ["claude", "codex"]) {
      const base = `runtime/runner-accounts/${engine}`;
      for (const method of ["GET", "POST"]) expect(workbenchBackendPath(method, base.split("/"))).toBe(api(base));
      expect(workbenchBackendPath("PUT", [...base.split("/"), "active"])).toBe(api(base + "/active"));
      const account = [...base.split("/"), "0123456789abcdef"];
      expect(workbenchBackendPath("DELETE", account)).toBe(api(account.join("/")));
      expect(workbenchBackendPath("POST", [...account, "login"])).toBe(api(account.join("/") + "/login"));
      expect(workbenchBackendPath("DELETE", [...base.split("/"), "active"])).toBeUndefined();
      expect(workbenchBackendPath("DELETE", [...base.split("/"), "0123456789ABCDEF"])).toBeUndefined();
    }
    expect(workbenchBackendPath("GET", ["runtime", "runner-accounts", "agy"])).toBeUndefined();
    for (const engine of ["claude", "codex", "agy"]) {
      expect(workbenchBackendPath("GET", ["runtime", "runner-usage", engine])).toBe(api("runtime/runner-usage/" + engine));
    }
    expect(workbenchBackendPath("GET", ["runtime", "runner-usage", "openai"])).toBeUndefined();
    expect(workbenchBackendPath("POST", ["runtime", "cli-accounts", "codex", "install"])).toBe(
      api("runtime/cli-accounts/codex/install"),
    );
    expect(workbenchBackendPath("POST", ["runtime", "installers", "ego-lite"])).toBe(api("runtime/installers/ego-lite"));
    expect(workbenchBackendPath("PUT", ["runtime", "default-models", "claude"])).toBe(api("runtime/default-models/claude"));
    expect(workbenchBackendPath("PUT", ["runtime", "default-models", "gemini"])).toBeUndefined();
  });
  it("lets the app read and set the device's usage-statistics choice", () => {
    expect(workbenchBackendPath("GET", ["analytics"])).toBe("/api/v1/analytics");
    expect(workbenchBackendPath("PUT", ["analytics"])).toBe("/api/v1/analytics");
    expect(workbenchBackendPath("POST", ["analytics", "page-views"])).toBe("/api/v1/analytics/page-views");
    expect(workbenchBackendPath("POST", ["analytics", "scope-notice"])).toBe("/api/v1/analytics/scope-notice");
    expect(workbenchBackendPath("DELETE", ["analytics"])).toBeUndefined();
  });
  it("exposes room schedule posts read-only", () => {
    const path = ["conversations", id, "monitors", "posts"];
    expect(workbenchBackendPath("GET", path)).toBe("/api/v1/" + path.join("/"));
    expect(workbenchBackendPath("POST", path)).toBeUndefined();
    expect(workbenchBackendPath("PATCH", path)).toBeUndefined();
  });
  it("allows only explicit state updates for valid checklist slots of a scoped run", () => {
    const prefix = ["conversations", id, "monitors", id, "runs", id, "checklist"];
    for (const index of ["0", "9", "10", "19"]) {
      const parts = [...prefix, index];
      expect(workbenchBackendPath("PATCH", parts)).toBe("/api/v1/" + parts.join("/"));
      expect(workbenchBackendPath("POST", parts)).toBeUndefined();
      expect(workbenchBackendPath("GET", parts)).toBeUndefined();
    }
    for (const index of ["", "01", "-1", "20", "1/0"]) {
      expect(workbenchBackendPath("PATCH", [...prefix, index])).toBeUndefined();
    }
  });
  it("keeps the session view read-only and scoped to one issued attempt", () => {
    expect(
      workbenchBackendPath("POST", ["runtime", "rooms", id, "cli-runs", id, "events"]),
    ).toBeUndefined();
    expect(workbenchBackendPath("GET", ["runtime", "rooms", id, "cli-runs", "events"])).toBe(
      undefined,
    );
  });
  it("reads token usage totals and runner settings only through their own operations", () => {
    expect(workbenchBackendPath("GET", ["runtime", "token-usage"])).toBe("/api/v1/runtime/token-usage");
    expect(workbenchBackendPath("GET", ["runtime", "rooms", id, "token-usage"])).toBe(
      `/api/v1/runtime/rooms/${id}/token-usage`,
    );
    expect(workbenchBackendPath("POST", ["runtime", "token-usage"])).toBeUndefined();
    expect(workbenchBackendPath("GET", ["runtime", "rooms", "room", "token-usage"])).toBeUndefined();
    expect(workbenchBackendPath("GET", ["runtime", "runner-usage", "claude"])).toBe(
      "/api/v1/runtime/runner-usage/claude",
    );
    expect(workbenchBackendPath("GET", ["runtime", "runner-usage", "codex"])).toBe(
      "/api/v1/runtime/runner-usage/codex",
    );
    expect(workbenchBackendPath("GET", ["runtime", "runner-usage", "openai"])).toBeUndefined();
    expect(workbenchBackendPath("PUT", ["runtime", "default-models", "anthropic"])).toBe(
      "/api/v1/runtime/default-models/anthropic",
    );
    expect(workbenchBackendPath("PUT", ["runtime", "default-models", "gemini"])).toBeUndefined();
  });
  it("rejects external targets, unexpected routes, and methods", () => {
    for (const path of [
      ["..", "auth"],
      ["https://outside"],
      ["runtime", "doctor/../admin"],
      ["runtime", "doctor%2f"],
      ["storage", ""],
    ]) {
      expect(workbenchBackendPath("GET", path)).toBeUndefined();
    }
    expect(
      workbenchBackendPath("POST", ["conversations", id, "monitors", "schedule-draft-context"]),
    ).toBe(`/api/v1/conversations/${id}/monitors/schedule-draft-context`);
    expect(
      workbenchBackendPath("GET", ["conversations", id, "monitors", "schedule-draft-context"]),
    ).toBeUndefined();
    expect(
      workbenchBackendPath("GET", ["conversations", id, "monitors", "runs", id, "screenshot"]),
    ).toBe(`/api/v1/conversations/${id}/monitors/runs/${id}/screenshot`);
    expect(
      workbenchBackendPath("DELETE", ["conversations", id, "monitors", "runs", id, "screenshot"]),
    ).toBe(`/api/v1/conversations/${id}/monitors/runs/${id}/screenshot`);
    expect(
      workbenchBackendPath("POST", ["conversations", id, "monitors", "runs", id, "screenshot"]),
    ).toBeUndefined();
    expect(
      workbenchBackendPath("DELETE", ["conversations", id, "documents", "runs", id]),
    ).toBeUndefined();
  });
});
