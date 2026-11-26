import { fireEvent, render, screen, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { beforeAll, expect, it, vi } from "vitest";

import { TooltipProvider } from "@/components/ui";

import { DayStory, PartsStory } from ".";

beforeAll(() => {
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
});

const wrap = (node: ReactNode) => render(<TooltipProvider>{node}</TooltipProvider>);

it("opens a login-wait slot and resumes the same run without a new one", () => {
  wrap(<DayStory locale="en" />);

  const slot = screen.getByRole("button", { name: "신규 입찰 공고 수집, 09:00, 로그인 대기" });
  fireEvent.click(slot);
  expect(slot).toHaveAttribute("aria-pressed", "true");

  fireEvent.click(screen.getByRole("button", { name: "Signed in · resume this run" }));
  expect(screen.getByText(/does not create a new run/)).toBeInTheDocument();
});

it("shows the stopped step with a screenshot and keeps the guess out of the status", () => {
  wrap(<DayStory locale="en" />);

  fireEvent.click(screen.getByRole("button", { name: /11월 25일/ }));
  fireEvent.click(
    screen.getByRole("button", { name: "견적 변경 확인, 15:00, 읽기 범위 확인 필요" }),
  );

  const panel = screen.getByRole("region", { name: /견적 변경 확인/ });
  expect(within(panel).getByRole("img", { name: /Screen when it stopped/ })).toBeInTheDocument();
  expect(within(panel).getByText("VLM guess · processed on this PC")).toBeInTheDocument();
  expect(within(panel).getByText("읽기 범위 확인 필요")).toBeInTheDocument();
});

it("flags the day with a consent-required run", () => {
  wrap(<DayStory locale="ko" />);
  expect(screen.getByText(/외부 요약 전송 동의가 없어/)).toBeInTheDocument();
  expect(
    screen.getByRole("button", { name: /11월 26일 목요일, 오늘, 확인 필요 2건/ }),
  ).toHaveAttribute("aria-pressed", "true");
});

it("selects a send scope, keeps the copy button reachable and dismisses the runner banner", () => {
  wrap(<PartsStory locale="en" />);

  const input = screen.getByRole("radio", { name: /This message only/ });
  const recent = screen.getByRole("radio", { name: /Include the last 3 turns/ });
  expect(input).toBeChecked();
  fireEvent.click(recent);
  expect(recent).toBeChecked();

  expect(screen.getByRole("button", { name: "명령 복사" })).toBeVisible();

  expect(screen.getByRole("alert")).toHaveTextContent("Codex is signed out");
  fireEvent.click(screen.getByRole("button", { name: "알림 닫기" }));
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
});
