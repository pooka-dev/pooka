import { describe, expect, it } from "vitest";

import en from "../../messages/workspace/en.json";
import ko from "../../messages/workspace/ko.json";
import { workspaceText } from "./workspace-copy";

describe("workspace copy", () => {
  it("keeps translated interface labels and interpolation variables intact", () => {
    const placeholders = (text: string) => [...text.matchAll(/\{\d+\}/g)].map(([token]) => token).sort();
    for (const catalog of [en, ko]) {
      for (const [key, value] of Object.entries(catalog)) {
        expect(value.trim(), key).not.toBe("");
        expect(placeholders(value), key).toEqual(placeholders(key));
        if (!/^\d+$/.test(key)) expect(value, key).not.toMatch(/^\d+$/);
      }
    }
  });

  it("keeps a filename verbatim while reordering the localized label", () => {
    const name = "거래처-{0}.xlsx";
    expect(workspaceText("en", "Preview of {0}", [name])).toBe("Preview of " + name);
    expect(workspaceText("ko", "Preview of {0}", [name])).toBe(name + " 미리보기");
  });
});
