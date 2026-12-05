import { render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { RuntimeAccountRow } from "./runtime-panel";
import type { RuntimeInfo } from "./shared";

function runtime(overrides: Partial<RuntimeInfo> = {}): RuntimeInfo {
  return {
    id: "codex",
    label: "Codex CLI",
    installed: true,
    auth: "configured",
    protocol: "ready",
    protected: false,
    available: true,
    location: "local",
    install_url: null,
    detail: "",
    model: null,
    ...overrides,
  };
}

it("shows the system default account with email, method and plan", () => {
  render(<RuntimeAccountRow runtime={runtime({ account: { source: "system", email: "fixture@example.com", plan: "pro", method: "chatgpt" } })} />);
  const row = screen.getByTestId("runtime-account-codex");
  expect(row).toHaveTextContent("시스템 기본값");
  expect(row).toHaveTextContent("활성");
  expect(row).toHaveTextContent("fixture@example.com · ChatGPT 계정 · Pro");
});

it("falls back when the account cannot be read", () => {
  render(<RuntimeAccountRow runtime={runtime({ id: "claude", label: "Claude Code", account: null })} />);
  expect(screen.getByTestId("runtime-account-claude")).toHaveTextContent("이 기기의 기본 로그인을 사용합니다.");
});

it("stays hidden until the runner is signed in or for non-CLI runtimes", () => {
  const { container } = render(
    <>
      <RuntimeAccountRow runtime={runtime({ auth: "not_configured" })} />
      <RuntimeAccountRow runtime={runtime({ id: "chrome", label: "Chrome" })} />
    </>,
  );
  expect(container).toBeEmptyDOMElement();
});
