"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import { useRef, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  AlertDialog,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog";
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
type Update = RuleRevision & { save?: Save };
type RemovalRead = {
  rules: Rule[];
  impact: { sheet: string; column: string; ready_run_count: number };
};

export function useColumnRules(path: string, resetConsent: () => void) {
  const query = useWorkbenchData<Rule[]>(path);
  const client = useQueryClient();
  const userId = useAuthStore((state) => state.user?.id);
  const queryKey = ["workbench", userId, path];
  const ruleUrl = (target: string) => "/workbench/" + path + "/" + encodeURIComponent(target);
  const readRemoval = ({ target, revision }: RuleRevision, confirm: boolean) =>
    apiClient.delete<RemovalRead>(ruleUrl(target), {
      body: { confirm, expected_revision: revision },
    });
  const action = useMutation({
    mutationFn: async ({ target, revision, save }: Update) =>
      save
        ? apiClient.put<Rule[]>(ruleUrl(target), { ...save, expected_revision: revision })
        : (await readRemoval({ target, revision }, true)).rules,
    onMutate: async () => {
      resetConsent();
      await client.cancelQueries({ queryKey, exact: true });
    },
    onSuccess: (rules) => client.setQueryData(queryKey, rules),
    onError: () => query.refetch(),
    retry: false,
  });
  const rules = query.data ?? [];
  const conflict = rules.some(
    (r) => r.kind && (r.state === "CHANGED" || r.state === "UNAVAILABLE"),
  );
  return {
    rules,
    conflict,
    loading: query.isPending,
    blocked: query.isPending || query.isError || action.isPending || conflict,
    pending: action.isPending,
    error: action.error ?? query.error,
    refresh: () => query.refetch(),
    update: action.mutate,
    remove: action.mutateAsync,
    inspectRemoval: (rule: RuleRevision) => readRemoval(rule, false),
  };
}

type Rules = ReturnType<typeof useColumnRules>;
function RuleForm({ rule, controls }: { rule: Rule; controls: Rules }) {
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
          <AlertDialogTrigger asChild>
            <Button type="button" size="sm" variant="ghost" disabled={controls.pending}>
              {ui("보호 열 해제")}
            </Button>
          </AlertDialogTrigger>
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
  const removed = useRef(false);
  const inspection = useMutation({
    mutationFn: controls.inspectRemoval,
    onError: (error) => {
      if (error instanceof ApiError && error.status === 409) return controls.refresh();
    },
    retry: false,
  });
  const rule = controls.rules.find((r) => r.target_ref === id) ?? controls.rules[0];
  const impact = inspection.data?.impact;
  const choice = inspection.variables;
  const stale =
    !!choice && (choice.target !== rule?.target_ref || choice.revision !== rule?.revision);
  const english = ui.locale === "en";
  const onOpenChange = (next: boolean) => {
    if (controls.pending) return;
    if (next && rule?.kind && rule.revision) {
      removed.current = false;
      inspection.reset();
      inspection.mutate({ target: rule.target_ref, revision: rule.revision });
    }
    setOpen(next);
  };
  const confirm = async () => {
    if (!choice || !impact || stale) return;
    try {
      await controls.remove(choice);
      removed.current = true;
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
    <AlertDialog open={open} onOpenChange={onOpenChange}>
      <div className="space-y-1">
        <details>
          <summary className="cursor-pointer text-sm">{ui("기억할 보호 열")}</summary>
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
                <RuleForm key={JSON.stringify(rule)} rule={rule} controls={controls} />
              </>
            )}
          </div>
        </details>
        {controls.conflict && (
          <p role="alert" className={hintClass}>
            {ui("기억한 보호 열의 머리글을 확인해야 실행할 수 있습니다.")}
          </p>
        )}
        <Notice error={controls.error} />
        {controls.error && (
          <Button type="button" size="sm" variant="ghost" onClick={() => controls.refresh()}>
            {ui("보호 열 다시 조회")}
          </Button>
        )}
      </div>
      <AlertDialogContent
        className="max-h-[90dvh] w-[calc(100%_-_2rem)] overflow-y-auto"
        onEscapeKeyDown={(event) => {
          if (controls.pending) event.preventDefault();
        }}
        onCloseAutoFocus={(event) => {
          if (removed.current || stale) {
            event.preventDefault();
            columnPicker.current?.focus();
          }
        }}
      >
        <AlertDialogHeader>
          <AlertDialogTitle>
            {english ? "Remove column protection?" : "보호 열 규칙을 해제할까요?"}
          </AlertDialogTitle>
          <AlertDialogDescription>
            {english
              ? "Future runs that select this column may include values covered only by this rule."
              : "이 열을 선택하는 다음 실행에서는 이 규칙으로만 가리던 값이 전송 내용에 남을 수 있습니다."}
          </AlertDialogDescription>
        </AlertDialogHeader>
        {inspection.isPending && (
          <p className={hintClass} role="status">
            {english ? "Checking affected runs…" : "영향 범위를 확인하는 중…"}
          </p>
        )}
        {impact && (
          <div className="space-y-1 text-sm wrap-anywhere">
            <p className="font-medium">
              {english
                ? `This chat · ${run.workbook_filename} · ${impact.sheet} ${impact.column}`
                : `이 채팅방 · ${run.workbook_filename} · ${impact.sheet} ${impact.column}열`}
            </p>
            <p className={hintClass}>
              {english
                ? `Ready runs selecting this column: ${impact.ready_run_count}`
                : `이 열을 선택한 준비 상태의 작업 ${impact.ready_run_count}개`}
            </p>
          </div>
        )}
        {stale && (
          <p role="alert" className={hintClass}>
            {english
              ? "The rule changed. Reopen to check its current impact."
              : "규칙이 바뀌었습니다. 다시 열어 최신 영향 범위를 확인하세요."}
          </p>
        )}
        <Notice error={inspection.error ?? controls.error} />
        <AlertDialogFooter>
          <AlertDialogCancel disabled={controls.pending}>{ui("취소")}</AlertDialogCancel>
          <Button
            type="button"
            variant="destructive"
            size="decision"
            disabled={!impact || stale || controls.pending}
            onClick={() => void confirm()}
          >
            {controls.pending
              ? english
                ? "Removing…"
                : "해제 중…"
              : english
                ? "Confirm removal"
                : "해제 확인"}
          </Button>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  );
}
