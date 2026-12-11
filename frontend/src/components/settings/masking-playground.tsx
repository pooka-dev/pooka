"use client";

import { useId, useState, type FormEvent, type KeyboardEvent } from "react";
import { Eraser, Plus } from "lucide-react";
import { MASKING_PREVIEW_LIMIT } from "@/api/masking-preview";
import { Button } from "@/components/ui/button";
import { Notice, checkboxClass, fieldClass, hintClass, sectionClass } from "@/components/workbench/shared";
import { useExtensionSettings, useUpdateExtensionSettings } from "@/domain/runtime/use-extension-settings";
import { useMaskingPreview } from "@/domain/runtime/use-masking-preview";
import { useWorkspaceText } from "@/lib/workspace-copy";
import { cn } from "@/lib/utils";

export interface MaskingSample {
  label: string;
  text: string;
}

/** Synthetic values only. Each one is caught by a rule that CLI chat applies. */
export const MASKING_SAMPLES: readonly MaskingSample[] = [
  { label: "전화번호", text: "연락처는 010-2345-6789입니다." },
  { label: "이메일", text: "회신은 kim.minji@example.co.kr로 보내 주세요." },
  { label: "이름·직함", text: "김민지 과장에게 전달해 주세요." },
  { label: "계좌번호", text: "입금 계좌는 국민은행 123456-78-901234입니다." },
  { label: "주민등록번호", text: "주민등록번호 900101-1234568" },
  { label: "카드번호", text: "카드번호 4111-1111-1111-1111" },
  { label: "사업자등록번호", text: "사업자등록번호 220-81-62517" },
  { label: "주소", text: "주소는 서울특별시 중구 세종대로 110입니다." },
];

export const MASKING_KIND_LABELS: Record<string, string> = {
  PER: "이름", ORG: "기관", TEL: "전화번호", ADDR: "주소", EMAIL: "이메일", ACCOUNT: "계좌번호",
  AMT: "금액", TERM: "보호 용어", RRN: "주민등록번호", BIZNO: "사업자등록번호", CARD: "카드번호",
  PASSPORT: "여권번호", IP: "IP 주소", BIRTH: "생년월일", CVC: "카드 보안 코드", LICENSE: "운전면허번호",
  ID: "식별번호", IPIN: "아이핀", SECRET: "비밀값", PLATE: "차량번호", ZIP: "우편번호",
};

/**
 * Type sample values and see what a CLI runner would receive in their place. The masking runs
 * on this device with the chat rules (and Korean NER when it is on); nothing is kept or sent.
 * Standalone so onboarding can show it too.
 */
export function MaskingPlayground({ samples = MASKING_SAMPLES, className }: {
  samples?: readonly MaskingSample[];
  className?: string;
}) {
  const ui = useWorkspaceText();
  const id = useId();
  const [text, setText] = useState("");
  const preview = useMaskingPreview();
  const extSettings = useExtensionSettings();
  const updateExt = useUpdateExtensionSettings();
  const pseudonymPreviewEnabled = extSettings.data?.pseudonym_preview_enabled ?? true;
  const result = preview.data;
  const stale = result !== undefined && preview.variables !== text;

  const check = () => {
    if (text.trim() && !preview.isPending) preview.mutate(text);
  };
  const submit = (event: FormEvent) => {
    event.preventDefault();
    check();
  };
  const shortcut = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === "Enter" && (event.metaKey || event.ctrlKey)) {
      event.preventDefault();
      check();
    }
  };
  const addSample = (sample: string) =>
    setText((current) => (current.trim() ? `${current.replace(/\s+$/, "")}\n${sample}` : sample).slice(0, MASKING_PREVIEW_LIMIT));
  const clear = () => {
    setText("");
    preview.reset();
  };

  return (
    <section className={cn(sectionClass, className)} aria-labelledby={`${id}-title`}>
      <h3 id={`${id}-title`} className="text-body font-semibold">{ui("가명처리 확인")}</h3>
      <p className={hintClass}>
        {ui("CLI 실행기에 보내기 전 바뀌는 모습을 미리 봅니다. 입력은 이 기기에서만 처리하고 저장하거나 보내지 않습니다.")}
      </p>
      <div className="border-workspace-divider flex items-start justify-between gap-3 rounded-md border p-3">
        <div className="grid gap-0.5">
          <label htmlFor={`${id}-pseudonym-preview`} className="text-body font-medium">
            {ui("가명 미리보기")}
          </label>
          <p className={hintClass}>
            {ui("실제 값에 마우스를 올리면 AI에게 보낸 가명을 보입니다")}
          </p>
        </div>
        <input
          id={`${id}-pseudonym-preview`}
          type="checkbox"
          className={checkboxClass}
          checked={pseudonymPreviewEnabled}
          disabled={updateExt.isPending}
          onChange={(e) =>
            updateExt.mutate({ pseudonym_preview_enabled: e.currentTarget.checked })
          }
        />
      </div>
      <form className="space-y-2" onSubmit={submit}>
        <div role="group" aria-label={ui("예시 넣기")} className="flex flex-wrap gap-1">
          {samples.map((sample) => (
            <Button key={sample.label} type="button" size="compact" variant="outline"
              onClick={() => addSample(sample.text)}>
              <Plus aria-hidden="true" />{ui(sample.label)}
            </Button>
          ))}
        </div>
        <label className={fieldClass} htmlFor={`${id}-input`}>{ui("확인할 문장")}</label>
        <textarea id={`${id}-input`} value={text} maxLength={MASKING_PREVIEW_LIMIT} rows={5}
          aria-describedby={`${id}-count`}
          className="border-input bg-card text-body focus-visible:outline-ring min-h-24 w-full min-w-0 resize-y rounded-md border px-3 py-2 focus-visible:outline-2 focus-visible:outline-offset-2"
          placeholder={ui("예: 김민지 과장 010-2345-6789, kim.minji@example.co.kr")}
          onChange={(event) => setText(event.target.value)} onKeyDown={shortcut} />
        <div className="flex flex-wrap items-center gap-2">
          <span id={`${id}-count`} className={cn(hintClass, "mr-auto tabular-nums")}>
            {ui("{0} / {1}자", [text.length.toLocaleString(), MASKING_PREVIEW_LIMIT.toLocaleString()])}
          </span>
          <Button type="button" size="sm" variant="ghost" disabled={!text && !result} onClick={clear}>
            <Eraser aria-hidden="true" />{ui("지우기")}
          </Button>
          <Button type="submit" size="sm" disabled={!text.trim() || preview.isPending}>
            {preview.isPending ? ui("확인하는 중…") : ui("가명처리 확인")}
          </Button>
        </div>
      </form>
      <Notice error={preview.error ?? updateExt.error} />
      {result && (
        <div className="space-y-2" aria-live="polite">
          {stale && <p role="status" className={hintClass}>{ui("입력이 바뀌었습니다. 다시 확인하면 결과를 새로 고칩니다.")}</p>}
          <h4 className="text-body font-semibold">{ui("실행기에 보내는 내용")}</h4>
          <pre data-testid="masking-output"
            className="bg-muted text-body rounded-md p-3 font-mono break-words whitespace-pre-wrap">{result.masked}</pre>
          {result.replacements.length ? (
            <table className="text-body w-full table-fixed border-collapse">
              <caption className={cn(hintClass, "text-left")}>
                {ui("가명 {0}개 · 채팅에서는 답변을 보여 줄 때 원래 값으로 되돌립니다.", [result.replacements.length])}
              </caption>
              <thead>
                <tr className="border-b text-left">
                  <th scope="col" className="py-1 pr-2 font-medium">{ui("가명")}</th>
                  <th scope="col" className="py-1 pr-2 font-medium">{ui("종류")}</th>
                  <th scope="col" className="py-1 font-medium">{ui("원래 값")}</th>
                </tr>
              </thead>
              <tbody>
                {result.replacements.map((row) => (
                  <tr key={`${row.start}-${row.token}`} className="border-b last:border-b-0 align-top">
                    <td className="py-1 pr-2 font-mono break-all">{row.token}</td>
                    <td className="py-1 pr-2">{ui(MASKING_KIND_LABELS[row.kind] ?? row.kind)}</td>
                    <td className="py-1 break-words">{row.original}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : <p className={hintClass}>{ui("바뀐 값이 없습니다. 그대로 보냅니다.")}</p>}
          <p className={hintClass}>
            {result.ner_enabled
              ? ui("한국어 NER이 켜져 있어 이름·기관·주소도 찾습니다.")
              : ui("한국어 NER이 꺼져 있어 직함이 붙지 않은 이름, 기관, 주소는 그대로 보낼 수 있습니다.")}
            {" "}{ui("대화방의 별칭 사전은 이 확인에 쓰지 않으며, 가명 표기는 확인할 때마다 달라집니다.")}
          </p>
        </div>
      )}
    </section>
  );
}
