import { render, screen, waitFor } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { ScriptArtifactView } from "./script-artifact-view";

vi.mock("@/lib/artifact-runtime/runtime", () => ({
  prepareReactArtifact: vi.fn(async () => ({ ok: false, reason: "unsupported", detail: "lodash" })),
}));

it("shows the reason and a disabled fix button under read-only permission", async () => {
  const onFix = vi.fn();
  render(
    <ScriptArtifactView
      kind="react"
      source={'import _ from "lodash";\nexport default () => null;'}
      title="표"
      canFix={false}
      onFix={onFix}
      onViewSource={() => undefined}
    />,
  );
  await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("지원하지 않는 라이브러리: lodash"));
  const fix = screen.getByRole("button", { name: /고쳐 달라고 쓰기/ });
  expect(fix).toBeDisabled();
  expect(screen.getAllByText("읽기만 권한에서는 바꿀 수 없습니다").length).toBeGreaterThan(0);
});

it("lets an editable chat ask the runner to fix the artifact", async () => {
  const onFix = vi.fn();
  render(
    <ScriptArtifactView
      kind="react"
      source={'import _ from "lodash";\nexport default () => null;'}
      title="표"
      canFix
      onFix={onFix}
      onViewSource={() => undefined}
    />,
  );
  const fix = await screen.findByRole("button", { name: /고쳐 달라고 쓰기/ });
  fix.click();
  expect(onFix).toHaveBeenCalledWith("지원하지 않는 라이브러리: lodash");
});
