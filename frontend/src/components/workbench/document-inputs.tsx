"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import { useId, useState } from "react";
import { useMutation } from "@tanstack/react-query";
import {
  emptyEntityBinding,
  entityBindingPayload,
  EntityBindingFields,
} from "./entity-binding-fields";
import type { EditorRequest } from "./workbook-editor";
import { ImageRedactionPanel } from "./image-redaction-panel";
import { FilePseudonymPanel } from "./file-pseudonym-panel";
import { Button } from "@/components/ui/button";
import { DropdownMenu, DropdownMenuContent, DropdownMenuRadioGroup, DropdownMenuRadioItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { Input } from "@/components/ui/input";
import { ChevronDown, ShieldCheck } from "lucide-react";
import { apiClient } from "@/lib/api-client";
import { uploadFile } from "@/lib/file-api";
import type { ChatMessageFile } from "@/types";
import {
  Notice,
  disclosureClass,
  fieldClass,
  sectionClass,
  selectClass,
  useWorkbenchAction,
  type DocumentRun,
} from "./shared";

type InputFile = Pick<ChatMessageFile, "id" | "filename">;

function FilePicker({
  label,
  accept,
  known,
  value,
  onSelect,
  disabled,
}: {
  label: string;
  accept: string;
  known: InputFile[];
  value?: InputFile;
  onSelect: (file?: InputFile) => void;
  disabled: boolean;
}) {
  const ui = useWorkspaceText();
  const upload = useMutation({ mutationFn: (file: File) => uploadFile(file), onSuccess: onSelect, retry: false });
  const choices = Array.from(
    new Map([...known, ...(value ? [value] : [])].map((f) => [f.id, f])).values(),
  );
  return (
    <fieldset disabled={disabled || upload.isPending} className="min-w-0 space-y-1">
      <legend className="text-body font-medium">{label}</legend>
      {!!choices.length && (
        <DropdownMenu modal={false}>
          <DropdownMenuTrigger asChild>
            <Button type="button" size="sm" variant="outline" className="w-full min-w-0 justify-between"
              aria-label={`${label} ${ui("목록")}${value ? ` · ${value.filename}` : ""}`}>
              <span className="truncate">{value?.filename ?? ui("방 파일 선택")}</span><ChevronDown aria-hidden="true" />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="start" className="max-w-[min(80vw,24rem)]">
            <DropdownMenuRadioGroup value={value?.id} onValueChange={(id) => onSelect(choices.find((file) => file.id === id))}>
              {choices.map((file) => <DropdownMenuRadioItem key={file.id} value={file.id}>{file.filename}</DropdownMenuRadioItem>)}
            </DropdownMenuRadioGroup>
          </DropdownMenuContent>
        </DropdownMenu>
      )}
      <Input
        aria-label={label + (" " + ui("업로드") + "")}
        type="file"
        accept={accept}
        onChange={(e) => {
          const file = e.target.files?.[0];
          e.target.value = "";
          if (file) {
            onSelect(undefined);
            upload.mutate(file);
          }
        }}
      />
      {upload.isPending && (
        <span role="status" className="text-meta">{ui("로컬에 저장 중…")}
        </span>
      )}
      <Notice error={upload.error} />
    </fieldset>
  );
}

export function DocumentInputs({
  roomId,
  path,
  files,
  runs,
  snapshot,
  created,
  editorRequest,
  openBook,
  openHancom,
  step,
  onStep,
}: {
  roomId: string;
  path: string;
  files: ChatMessageFile[];
  runs: DocumentRun[];
  snapshot?: InputFile;
  created: (run: DocumentRun) => void;
  editorRequest?: EditorRequest;
  openBook?: (id: string) => void;
  openHancom: (file: InputFile) => void;
  step: number;
  onStep: (step: number) => void;
}) {
  const ui = useWorkspaceText();
  const formId = useId();
  const [book, setBook] = useState<InputFile | undefined>(editorRequest?.book);
  const [source, setSource] = useState<InputFile | undefined>(snapshot);
  const [sheet, setSheet] = useState(editorRequest?.sheet ?? "");
  const [additional, setAdditional] = useState("");
  const [binding, setBinding] = useState(emptyEntityBinding);
  function selectBook(file?: InputFile) {
    setBook(file);
    if (file?.id !== book?.id) setBinding(emptyEntityBinding);
  }
  function selectSource(file?: InputFile) {
    setSource(file);
    if (file?.id !== source?.id) setBinding(emptyEntityBinding);
  }
  const [cell, setCell] = useState(editorRequest?.cell ?? "");
  const [filePanelOpen, setFilePanelOpen] = useState(false);
  const action = useWorkbenchAction(() => {});
  return (
    <form
      className={sectionClass}
      onSubmit={(e) => {
        e.preventDefault();
        if (step !== 3 || !book || !source || !cell || !sheet.trim()) return;
        action.mutate(async () => {
          const extra = additional
            .split(/\r?\n/)
            .map((v) => v.trim())
            .filter(Boolean)
            .map((line) => {
              const at = line.lastIndexOf("!");
              const name = at === -1 ? sheet : line.slice(0, at);
              const address = line.slice(at + 1).toUpperCase();
              if (!name || name.length > 31 || !/^[A-Z]{1,3}[1-9][0-9]{0,6}$/.test(address))
                throw new Error("추가 셀은 한 줄에 한 개씩 시트명!B4 형식으로 입력하세요.");
              return { sheet: name, cell: address };
            });
          if (extra.length > 31) throw new Error("한 번에 32개 셀까지 선택할 수 있습니다.");
          const target = { sheet, cell: cell.trim().toUpperCase() };
          const entityBinding = entityBindingPayload(binding, [target, ...extra]);
          const run = await apiClient.post<DocumentRun>("/workbench/" + path, {
            workbook_id: book.id,
            ...(book.id === editorRequest?.book.id ? { edit_id: editorRequest.edit_id } : {}),
            ...(extra.length ? { additional_targets: extra } : {}),
            source_id: source.id,
            ...target,
            ...(entityBinding ? { entity_binding: entityBinding } : {}),
          });
          created(run);
        });
      }}
    >
      <div hidden={step !== 0} className="space-y-3">
        <FilePicker
          label={ui("기준 통합문서")}
          accept=".xlsx"
          disabled={action.isPending}
          value={book}
          onSelect={selectBook}
          known={[
            ...files.filter((f) => /\.xlsx$/i.test(f.filename)),
            ...runs.map((r) => ({ id: r.workbook_id, filename: r.workbook_filename })),
          ]}
        />
        {book && openBook && <Button type="button" variant="ghost" size="sm" onClick={() => openBook(book.id)}>{ui("장부 편집")}</Button>}
        <Button type="button" disabled={!book || action.isPending} onClick={() => onStep(1)}>{ui("근거 선택 계속")}</Button>
      </div>
      <div hidden={step !== 1} className="space-y-3">
        <FilePicker
          label={ui("근거 자료")}
          accept=".hwp,.hwpx,.txt"
          disabled={action.isPending}
          value={source}
          onSelect={selectSource}
          known={[
            ...files.filter((f) => /\.(hwp|hwpx|txt)$/i.test(f.filename)),
            ...runs.map((r) => ({ id: r.source_id, filename: r.source_filename })),
            ...(snapshot ? [snapshot] : []),
          ]}
        />
        {source && /\.hwp[x]?$/i.test(source.filename) &&
          <Button type="button" variant="ghost" size="sm" onClick={() => openHancom(source)}>{ui("한글 페이지 보기")}</Button>}
        <ImageRedactionPanel conversationId={roomId} onEvidence={(id, filename) => selectSource({ id, filename })} />
        <Button type="button" disabled={!source || !book || action.isPending} onClick={() => onStep(2)}>{ui("보호 확인 계속")}</Button>
      </div>
      <div hidden={step !== 2} className="space-y-3">
        <p className="text-body flex items-start gap-2"><ShieldCheck aria-hidden="true" className="text-status-success size-4 shrink-0" />
          {ui("AI에 보낼 때 탐지한 개인정보를 기기에서 가리고, 전송 내용을 먼저 보여줍니다.")}</p>
        <details onToggle={(event) => setFilePanelOpen(event.currentTarget.open)}>
          <summary className={disclosureClass}>{ui("가명 사본 만들기 · 선택 사항")}</summary>
          <div className="pt-2">
            <FilePseudonymPanel resolveRoom={async () => roomId} open={step === 2 && filePanelOpen} />
          </div>
        </details>
        <Button type="button" disabled={!source || !book || action.isPending} onClick={() => onStep(3)}>{ui("변경할 셀 선택")}</Button>
      </div>
      <div hidden={step !== 3} className="space-y-3">
      <div className="grid grid-cols-2 gap-3">
        <label htmlFor={formId + "-0"} className={fieldClass}>{ui("시트 이름")}
          <Input
            id={formId + "-0"}
            required
            maxLength={31}
            value={sheet}
            onChange={(e) => setSheet(e.target.value)}
            placeholder={ui("현황")}
          />
        </label>
        <label htmlFor={formId + "-1"} className={fieldClass}>{ui("셀 주소")}
          <Input
            id={formId + "-1"}
            required
            maxLength={10}
            pattern="[A-Za-z]{1,3}[1-9][0-9]{0,6}"
            value={cell}
            onChange={(e) => setCell(e.target.value)}
            placeholder="B4"
          />
        </label>
      </div>
      <details>
        <summary className={disclosureClass}>{ui("여러 셀 선택")}</summary>
        <label className={fieldClass}>{ui("추가 셀 (한 줄에 한 개)")}
          <textarea
            className={selectClass}
            value={additional}
            onChange={(e) => setAdditional(e.target.value)}
            placeholder={ui("B5 다른 시트!C4")}
          />
        </label>
      </details>
      <EntityBindingFields
        draft={binding}
        sheet={sheet}
        disabled={action.isPending || !book || !source}
        onChange={setBinding}
      />
      <Button type="submit" disabled={!book || !source || action.isPending}>
        {action.isPending ? ui("자료 확인 중…") : ui("근거와 기준값 확인")}
      </Button>
      <Notice error={action.error} />
      </div>
    </form>
  );
}
