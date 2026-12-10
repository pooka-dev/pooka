"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import { useLayoutEffect, useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { ApiError, apiClient } from "@/lib/api-client";
import { useAuthStore } from "@/stores";
import {
  Notice,
  fieldClass,
  hintClass,
  selectClass,
  useWorkbenchData,
  type DocumentRun,
} from "./shared";

const kinds = {
  PER: "성명",
  ORG: "기관·거래처",
  ADDR: "주소",
  TEL: "연락처",
  EMAIL: "이메일",
  ACCOUNT: "계좌",
  AMT: "금액",
  TERM: "내부 용어",
};
type Kind = keyof typeof kinds;
interface Rule {
  target_ref: string;
  column: string;
  header_row: number | null;
  header_label: string | null;
  kind: Kind | null;
  state: "UNSET" | "ACTIVE" | "CHANGED" | "UNAVAILABLE";
  revision: string | null;
}
type Save = { kind: Kind; header_row?: number };
type RuleRevision = { target: string; revision: string | null };
type Update = RuleRevision & { save: Save };
type RemovalApproval = RuleRevision & { impactToken: string };
type RemovalRead = {
  rules: Rule[];
  impact: { sheet: string; column: string; ready_run_count: number };
  impact_token: string | null;
};

export function useColumnRules(path: string, resetConsent: () => void) {
  const query = useWorkbenchData<Rule[]>(path);
  const client = useQueryClient();
  const userId = useAuthStore((state) => state.user?.id);
  const queryKey = ["workbench", userId, path];
  const ruleUrl = (target: string) => "/workbench/" + path + "/" + encodeURIComponent(target);
  const mutationOptions = {
    onMutate: async () => {
      resetConsent();
      await client.cancelQueries({ queryKey, exact: true });
    },
    onSuccess: (rules: Rule[]) => client.setQueryData(queryKey, rules),
    onError: () => query.refetch(),
    retry: false,
  };
  const save = useMutation({
    ...mutationOptions,
    mutationFn: ({ target, revision, save }: Update) =>
      apiClient.put<Rule[]>(ruleUrl(target), { ...save, expected_revision: revision }),
  });
  const remove = useMutation({
    ...mutationOptions,
    mutationFn: async ({ target, revision, impactToken }: RemovalApproval) => {
      const result = await apiClient.delete<RemovalRead>(ruleUrl(target), {
        body: { confirm: true, expected_revision: revision, impact_token: impactToken },
      });
      return result.rules;
    },
  });
  const pending = save.isPending || remove.isPending;
  const rules = query.data ?? [];
  const conflict = rules.some(
    (r) => r.kind && (r.state === "CHANGED" || r.state === "UNAVAILABLE"),
  );
  return {
    rules,
    conflict,
    loading: query.isPending,
    blocked: query.isPending || query.isError || pending || conflict,
    pending,
    error: remove.error ?? save.error ?? query.error,
    removalError: remove.error,
    refresh: () => query.refetch(),
    update: save.mutate,
    remove: remove.mutateAsync,
    resetRemoval: remove.reset,
    inspectRemoval: ({ target, revision }: RuleRevision) =>
      apiClient.delete<RemovalRead>(ruleUrl(target), {
        body: { confirm: false, expected_revision: revision },
      }),
  };
}

type Rules = ReturnType<typeof useColumnRules>;
function RuleForm({ rule, controls, onRemove }: { rule: Rule; controls: Rules; onRemove: (trigger: HTMLButtonElement) => void }) {
  const ui = useWorkspaceText();
  const [kind, setKind] = useState<Kind>(rule.kind ?? "TERM");
  const [row, setRow] = useState(rule.header_row ? String(rule.header_row) : "");
  return (
    <div className="space-y-2 border-t pt-2">
      <p className={hintClass}>
        {rule.header_label
          ? ui("확인된 머리글 · {0}행 {1}", [rule.header_row, rule.header_label])
          : ui("확인된 머리글이 없습니다.")}
        {rule.state === "CHANGED" &&
          " " +
            ui("저장한 머리글과 달라졌습니다. 현재 열을 확인한 뒤 다시 지정하거나 해제하세요.") +
            ""}
        {rule.state === "UNAVAILABLE" && " " + ui("읽을 수 있는 머리글이 있는지 확인하세요.") + ""}
      </p>
      <div className="grid grid-cols-2 gap-2">
        <label className={fieldClass}>
          {ui("머리글 행")}
          <select
            className={selectClass}
            value={row}
            disabled={controls.pending || rule.state === "UNAVAILABLE"}
            onChange={(e) => setRow(e.target.value)}
          >
            <option value="">{ui("자동 확인")}</option>
            {[1, 2, 3].map((r) => (
              <option key={r} value={r}>
                {ui("{0}행", [r])}
              </option>
            ))}
          </select>
        </label>
        <label className={fieldClass}>
          {ui("보호 유형")}
          <select
            className={selectClass}
            value={kind}
            disabled={controls.pending || rule.state === "UNAVAILABLE"}
            onChange={(e) => setKind(e.target.value as Kind)}
          >
            {Object.entries(kinds).map(([key, name]) => (
              <option key={key} value={key}>
                {name}
              </option>
            ))}
          </select>
        </label>
      </div>
      <div className="flex flex-wrap gap-2">
        <Button
          type="button"
          size="sm"
          variant="outline"
          disabled={controls.pending || rule.state === "UNAVAILABLE"}
          onClick={() =>
            controls.update({
              target: rule.target_ref,
              revision: rule.revision,
              save: { kind, ...(row ? { header_row: Number(row) } : {}) },
            })
          }
        >
          {rule.state === "CHANGED" ? ui("머리글 확인 후 다시 지정") : ui("이 방에서 보호 열 기억")}
        </Button>
        {rule.kind && rule.revision && (
            <Button type="button" size="sm" variant="ghost" disabled={controls.pending} onClick={(event) => onRemove(event.currentTarget)}>
              {ui("보호 열 해제")}
            </Button>
        )}
      </div>
    </div>
  );
}

export function ColumnRules({ run, controls }: { run: DocumentRun; controls: Rules }) {
  const ui = useWorkspaceText();
  const [id, setId] = useState("");
  const [open, setOpen] = useState(false);
  const columnPicker = useRef<HTMLSelectElement>(null);
  const reviewHeading = useRef<HTMLHeadingElement>(null);
  const removalOpener = useRef<HTMLButtonElement>(null);
  const restoreColumnFocus = useRef(false);
  const pendingOpenFocus = useRef<"open" | "close" | null>(null);
  useLayoutEffect(() => {
    const target = pendingOpenFocus.current;
    if (!target) return;
    pendingOpenFocus.current = null;
    (target === "open"
      ? reviewHeading.current
      : removalOpener.current?.isConnected
        ? removalOpener.current
        : columnPicker.current
    )?.focus({ preventScroll: true });
  }, [open]);
  useLayoutEffect(() => {
    if (open || controls.pending || !restoreColumnFocus.current) return;
    restoreColumnFocus.current = false;
    columnPicker.current?.focus({ preventScroll: true });
  }, [controls.pending, open]);
  const inspection = useMutation({
    mutationFn: controls.inspectRemoval,
    onError: (error) => {
      if (error instanceof ApiError && error.status === 409) return controls.refresh();
    },
    retry: false,
  });
  const rule = controls.rules.find((r) => r.target_ref === id) ?? controls.rules[0];
  const impact = inspection.data?.impact;
  const impactToken = inspection.data?.impact_token;
  const choice = inspection.variables;
  const stale =
    (controls.removalError instanceof ApiError && controls.removalError.status === 409) ||
    (!!choice && (choice.target !== rule?.target_ref || choice.revision !== rule?.revision));
  const onOpenChange = (next: boolean) => {
    if (controls.pending) return;
    if (next && rule?.kind && rule.revision) {
      controls.resetRemoval();
      inspection.reset();
      inspection.mutate({ target: rule.target_ref, revision: rule.revision });
    }
    pendingOpenFocus.current = next ? "open" : "close";
    setOpen(next);
  };
  const confirm = async () => {
    if (!choice || !impact || !impactToken || stale) return;
    try {
      await controls.remove({ ...choice, impactToken });
      restoreColumnFocus.current = true;
      setOpen(false);
    } catch {
      // The mutation exposes the server's error and refreshes the current rule.
    }
  };
  const targetName = (r: Rule) => {
    const target = run.targets.find((t) => t.target_ref === r.target_ref);
    return target
      ? ui("{0} · {1}열 ({2})", [target.sheet, r.column, target.cell])
      : r.column + ui("열");
  };
  return (
    <>
      <div className="space-y-1">
        <details>
          <summary className="cursor-pointer text-body">{ui("기억할 보호 열")}</summary>
          <div className="mt-2 space-y-2">
            <p className={hintClass}>
              {ui("같은 채팅방에서 이 통합문서의 선택 열을 다시 사용할 때 적용합니다.")}
            </p>
            {controls.loading && (
              <p role="status" className={hintClass}>
                {ui("보호 열 조회 중…")}
              </p>
            )}
            {rule && (
              <>
                <label className={fieldClass}>
                  {ui("통합문서 열")}
                  <select
                    ref={columnPicker}
                    className={selectClass}
                    value={rule.target_ref}
                    disabled={controls.pending}
                    onChange={(e) => setId(e.target.value)}
                  >
                    {controls.rules.map((r) => (
                      <option key={r.target_ref} value={r.target_ref}>
                        {targetName(r)}
                        {r.kind ? " · " + ui(kinds[r.kind]) : ""}
                      </option>
                    ))}
                  </select>
                </label>
                <RuleForm key={JSON.stringify(rule)} rule={rule} controls={controls} onRemove={(trigger) => {
                  removalOpener.current = trigger; onOpenChange(true);
                }} />
              </>
            )}
          </div>
        </details>
        {controls.conflict && (
          <p role="alert" className={hintClass}>
            {ui("기억한 보호 열의 머리글을 확인해야 실행할 수 있습니다.")}
          </p>
        )}
        <Notice error={open ? undefined : controls.error} />
        {!open && controls.error && (
          <Button type="button" size="sm" variant="ghost" onClick={() => controls.refresh()}>
            {ui("보호 열 다시 조회")}
          </Button>
        )}
      </div>
      {open && <section aria-label={ui("보호 열 규칙을 해제할까요?")} className="border-workspace-divider space-y-3 rounded-md border p-3">
        <h3 ref={reviewHeading} tabIndex={-1} className="text-body font-semibold">{ui("보호 열 규칙을 해제할까요?")}</h3>
        <p className={hintClass}>{ui(
          "이 열을 선택하는 다음 실행에서는 이 규칙으로만 가리던 값이 전송 내용에 남을 수 있습니다.",
        )}</p>
        {inspection.isPending && (
          <p className={hintClass} role="status">
            {ui("영향 범위를 확인하는 중…")}
          </p>
        )}
        {impact && (
          <div className="space-y-1 text-body wrap-anywhere">
            <p className="font-medium">
              {ui("이 채팅방 · {0} · {1} {2}열", [
                run.workbook_filename,
                impact.sheet,
                impact.column,
              ])}
            </p>
            <p className={hintClass}>
              {ui("이 열을 선택한 준비 상태의 작업 {0}개", [impact.ready_run_count])}
            </p>
          </div>
        )}
        {stale && (
          <p role="alert" className={hintClass}>
            {ui("대화상자를 다시 열어 최신 영향 범위를 확인하세요.")}
          </p>
        )}
        <Notice error={inspection.error ?? controls.removalError} />
        <div className="flex flex-wrap gap-2">
          <Button type="button" variant="outline" disabled={controls.pending} onClick={() => onOpenChange(false)}>{ui("취소")}</Button>
          <Button
            type="button"
            variant="destructive"
            size="decision"
            disabled={!impact || !impactToken || stale || controls.pending}
            onClick={() => void confirm()}
          >
            {ui(controls.pending ? "해제 중…" : "해제 확인")}
          </Button>
        </div>
      </section>}
    </>
  );
}
