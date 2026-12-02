import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { BrowserProfiles } from "@/api/browser-profiles";
import { apiClient } from "@/lib/api-client";
import { BrowserProfileSettings } from "./browser-profiles";

afterEach(() => vi.restoreAllMocks());

const listed: BrowserProfiles = {
  available: true,
  chosen: null,
  profiles: [
    { id: "Profile 3", name: "가족", default: false },
    { id: "Profile 1", name: "나", default: true },
  ],
  importable: [{ browser: "chrome", browser_name: "Chrome", profile: "Default", name: "업무", email: "me@example.com" }],
};

function show() {
  render(
    <QueryClientProvider client={new QueryClient()}>
      <BrowserProfileSettings />
    </QueryClientProvider>,
  );
}

it("defaults to ego lite's own default profile and saves another choice", async () => {
  vi.spyOn(apiClient, "get").mockResolvedValue(listed);
  const put = vi.spyOn(apiClient, "put").mockResolvedValue({ ...listed, chosen: "Profile 3" });
  show();

  const select = await screen.findByRole("combobox", { name: "ego lite 프로필" });
  expect(select).toHaveValue("");
  expect(within(select).getByRole("option", { name: "ego lite 기본 프로필 (나)" })).toBeInTheDocument();
  fireEvent.change(select, { target: { value: "Profile 3" } });

  await waitFor(() => expect(put).toHaveBeenCalledWith("/workbench/runtime/browser-profile", { profile: "Profile 3" }));
  await waitFor(() => expect(select).toHaveValue("Profile 3"));
});

it("imports a Chrome profile into ego lite only after confirming", async () => {
  vi.spyOn(apiClient, "get").mockResolvedValue(listed);
  const post = vi.spyOn(apiClient, "post").mockResolvedValue({ ...listed, chosen: "Profile 4" });
  show();

  fireEvent.click(await screen.findByRole("button", { name: "ego lite로 가져오기" }));
  const dialog = screen.getByRole("dialog", { name: "Chrome · 업무 (me@example.com) 프로필을 ego lite로 가져올까요?" });
  expect(post).not.toHaveBeenCalled();
  fireEvent.click(within(dialog).getByRole("button", { name: "가져오기" }));

  await waitFor(() => expect(post).toHaveBeenCalledWith(
    "/workbench/runtime/browser-profiles/import", { browser: "chrome", profile: "Default" },
  ));
});

it("warns when the chosen profile is gone from ego lite", async () => {
  vi.spyOn(apiClient, "get").mockResolvedValue({ ...listed, chosen: "Profile 9" });
  show();
  expect(await screen.findByRole("alert")).toHaveTextContent("고른 프로필이 ego lite에 없습니다.");
  expect(screen.getByRole("combobox", { name: "ego lite 프로필" })).toHaveValue("Profile 9");
});
