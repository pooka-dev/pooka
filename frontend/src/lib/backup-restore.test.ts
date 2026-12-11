import { describe, expect, it } from "vitest";

import { backupRestoreTarget } from "./backup-restore";

describe("backupRestoreTarget", () => {
  it("restores to the recorded original location", () => {
    expect(
      backupRestoreTarget({ name: "user-note-20261211-074419.txt", original: "user-note.txt" }),
    ).toBe("user-note.txt");
    expect(
      backupRestoreTarget({ name: "plan-20261211-074419-2.md", original: "docs/plan.md" }),
    ).toBe("docs/plan.md");
  });

  it("falls back to files/ without the timestamp for older backups", () => {
    expect(backupRestoreTarget({ name: "report-20261211-074419.xlsx" })).toBe("files/report.xlsx");
    expect(
      backupRestoreTarget({ name: "report-before-restore-20261211-074419.xlsx", original: null }),
    ).toBe("files/report.xlsx");
  });
});
