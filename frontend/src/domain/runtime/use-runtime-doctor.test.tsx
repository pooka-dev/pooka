import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { apiClient } from "@/lib/api-client";
import { useAuthStore } from "@/stores";
import { runtimeDoctorChecking, runtimeDoctorKey, useRuntimeDoctor } from "./use-runtime-doctor";

beforeEach(() => useAuthStore.setState({ user: { id: "user-1" } as never }));
afterEach(() => vi.restoreAllMocks());

function Probe() {
  const doctor = useRuntimeDoctor();
  return <p>{runtimeDoctorChecking(doctor) ? "checking" : "ready"}</p>;
}

describe("useRuntimeDoctor", () => {
  it("checks once, then reopening a room reuses the report without the check message", async () => {
    const get = vi.spyOn(apiClient, "get").mockResolvedValue({ runtimes: [], priorities: {} });
    const client = new QueryClient();
    const first = render(<QueryClientProvider client={client}><Probe /></QueryClientProvider>);
    expect(screen.getByText("checking")).toBeInTheDocument();
    await screen.findByText("ready");
    first.unmount();

    render(<QueryClientProvider client={client}><Probe /></QueryClientProvider>);
    expect(screen.getByText("ready")).toBeInTheDocument();
    expect(get).toHaveBeenCalledTimes(1);
  });

  it("rereads in the background after an account change and keeps showing ready", async () => {
    const get = vi.spyOn(apiClient, "get").mockResolvedValue({ runtimes: [], priorities: {} });
    const client = new QueryClient();
    render(<QueryClientProvider client={client}><Probe /></QueryClientProvider>);
    await screen.findByText("ready");
    void client.invalidateQueries({ queryKey: runtimeDoctorKey("user-1") });
    await waitFor(() => expect(get).toHaveBeenCalledTimes(2));
    expect(screen.getByText("ready")).toBeInTheDocument();
  });
});

describe("runtimeDoctorChecking", () => {
  const base = { isPending: false, isFetching: false, data: undefined as unknown, isError: false };

  it("shows the check again when rereading after a failed check", () => {
    expect(runtimeDoctorChecking({ ...base, isFetching: true, isError: true })).toBe(true);
    expect(runtimeDoctorChecking({ ...base, isFetching: true, isError: true, data: { runtimes: [] } })).toBe(true);
  });
});
