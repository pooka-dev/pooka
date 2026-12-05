"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useRef } from "react";
import {
  cancelCliLogin,
  disconnectCliAccount,
  readCliLogin,
  openCliInstall,
  openCliTerminal,
  startCliLogin,
  submitCliLoginCode,
  type CliAccountEngine,
  type CliAccountStatus,
} from "@/api/cli-accounts";
import { useAuthStore } from "@/stores";

const WAITING_POLL_MS = 1500;

/** Sign-in state of one device CLI. A finished sign-in or disconnect rereads the runtime doctor. */
export function useCliAccount(engine: CliAccountEngine) {
  const userId = useAuthStore((state) => state.user?.id);
  const client = useQueryClient();
  const key = ["cli-account", userId, engine];
  const doctor = ["workbench", userId, "runtime/doctor"];
  const status = useQuery({
    queryKey: key,
    queryFn: ({ signal }) => readCliLogin(engine, signal),
    refetchInterval: (query) => (query.state.data?.state === "waiting" ? WAITING_POLL_MS : false),
    staleTime: 0,
    retry: false,
  });
  const state = status.data?.state;
  const previous = useRef(state);
  useEffect(() => {
    if (previous.current === "waiting" && state === "connected") {
      void client.invalidateQueries({ queryKey: doctor });
      void client.invalidateQueries({ queryKey: ["runner-accounts", userId, engine] });
    }
    previous.current = state;
  });
  // A status read that started before the change must not overwrite its result.
  const store = async (data: CliAccountStatus) => {
    await client.cancelQueries({ queryKey: key });
    client.setQueryData(key, data);
  };
  const start = useMutation({
    mutationFn: (account?: string | null) => startCliLogin(engine, account),
    onSuccess: store,
  });
  const cancel = useMutation({ mutationFn: () => cancelCliLogin(engine), onSuccess: store });
  const submitCode = useMutation({
    mutationFn: (code: string) => submitCliLoginCode(engine, code),
    onSuccess: store,
  });
  const terminal = useMutation({ mutationFn: () => openCliTerminal(engine), onSuccess: store });
  const install = useMutation({ mutationFn: () => openCliInstall(engine), onSuccess: store });
  const disconnect = useMutation({
    mutationFn: () => disconnectCliAccount(engine),
    onSuccess: async (data) => {
      await store(data);
      await client.invalidateQueries({ queryKey: doctor });
    },
  });
  /** Reread the runtime doctor, e.g. while the user signs in from a terminal. */
  const recheck = useCallback(
    () => client.invalidateQueries({ queryKey: ["workbench", userId, "runtime/doctor"] }),
    [client, userId],
  );
  return {
    status: status.data,
    error: start.error ?? cancel.error ?? submitCode.error ?? terminal.error ?? install.error
      ?? disconnect.error ?? status.error,
    start,
    cancel,
    submitCode,
    terminal,
    install,
    recheck,
    disconnect,
  };
}
