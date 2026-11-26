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
  it("allows room CLI preference updates without opening another operation", () => {
    const path = ["runtime", "rooms", id, "cli-preferences"];
    expect(workbenchBackendPath("PUT", path)).toBe(`/api/v1/runtime/rooms/${id}/cli-preferences`);
    expect(workbenchBackendPath("GET", path)).toBeUndefined();
    expect(workbenchBackendPath("POST", path)).toBeUndefined();
    expect(
      workbenchBackendPath("PUT", ["runtime", "rooms", "room", "cli-preferences"]),
    ).toBeUndefined();
  });
  it("keeps the session view read-only and scoped to one issued attempt", () => {
    expect(
      workbenchBackendPath("POST", ["runtime", "rooms", id, "cli-runs", id, "events"]),
    ).toBeUndefined();
    expect(workbenchBackendPath("GET", ["runtime", "rooms", id, "cli-runs", "events"])).toBe(
      undefined,
    );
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
      workbenchBackendPath("DELETE", ["conversations", id, "documents", "runs", id]),
    ).toBeUndefined();
  });
});
