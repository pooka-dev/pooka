"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type { CliAccountStatus } from "@/api/cli-accounts";
import {
  addRunnerAccount,
  chooseRunnerAccount,
  readRunnerAccounts,
  removeRunnerAccount,
  type AccountEngine,
  type RunnerAccountList,
} from "@/api/runner-accounts";
import { useAuthStore } from "@/stores";

/** Added accounts of one CLI. Changes reread the runtime doctor, which reports the active account. */
export function useRunnerAccounts(engine: AccountEngine) {
  const userId = useAuthStore((state) => state.user?.id);
  const client = useQueryClient();
  const key = ["runner-accounts", userId, engine];
  const doctor = ["workbench", userId, "runtime/doctor"];
  const list = useQuery({
    queryKey: key,
    queryFn: ({ signal }) => readRunnerAccounts(engine, signal),
    staleTime: 0,
    retry: false,
  });
  const settle = async (data: RunnerAccountList) => {
    client.setQueryData(key, data);
    await client.invalidateQueries({ queryKey: doctor });
  };
  const add = useMutation({
    mutationFn: (label?: string) => addRunnerAccount(engine, label),
    onSuccess: async ({ login }) => {
      client.setQueryData<CliAccountStatus>(["cli-account", userId, engine], login);
      await client.invalidateQueries({ queryKey: key });
    },
  });
  const choose = useMutation({
    mutationFn: (account: string | null) => chooseRunnerAccount(engine, account),
    onSuccess: settle,
  });
  const remove = useMutation({
    mutationFn: (account: string) => removeRunnerAccount(engine, account),
    onSuccess: settle,
  });
  return {
    list: list.data,
    pending: list.isPending,
    refetch: list.refetch,
    error: add.error ?? choose.error ?? remove.error ?? list.error,
    add,
    choose,
    remove,
  };
}
