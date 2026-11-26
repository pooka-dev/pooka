"use client";

import { useId, useRef, useState, type FormEvent } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { apiClient } from "@/lib/api-client";
import {
  Notice,
  fieldClass,
  hintClass,
  roomPath,
  sectionClass,
  selectClass,
  useWorkbenchData,
} from "./shared";

type Kind = "web" | "reminder" | "review" | "summary" | "modify";
type Recurrence = {
  interval_minutes: number;
  timezone: string;
  at_time: string | null;
  weekday: number | null;
};
type Source = { id: string; filename: string; format: "text" | "workbook" };
type Proposal = { id: string; deadline: string };
type Intent = { status: "ordinary" | "needs_time" | "proposal"; recurrence: Recurrence | null };

const labels: Record<Kind, string> = {
  web: "웹 페이지 확인",
  reminder: "고정 알림",
  review: "방 자료 검토",
  summary: "방 자료 요약",
  modify: "XLSX 변경 초안",
};
const days = ["월", "화", "수", "목", "금", "토", "일"];
const zone = () => Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
const reservation =
  /(?:예약(?:을)?\s*(?:(?:등록|설정)\s*)?(?:해\s*(?:줘|주세요|줄래요)|등록|설정)|(?:예약|스케줄)(?:을|로)?\s*(?:잡아|걸어)\s*(?:줘|주세요|줄래요))[.!?。]*$/u;
const abbreviatedReservation =
  /예약(?:을)?\s*(?:(?:등록|설정)\s*)?(?:해\s*)?(?:줘|주세요|줄래요)?[.!?。]*$/u;
const recurrencePhrase =
  /매일|날마다|매주|요일마다|분마다|분\s*간격으로|격주|평일|주말|매월|매달|매년/u;
const command =
  /(?:알려|확인해|실행해|점검해|보내|정리해|찾아|걸어|요약해|검토해|수정해|고쳐|바꿔|업데이트해)\s*(?:줘|주세요|줄래요)[.!?。]*$/u;

export function isScheduleComposerCandidate(text: string): boolean {
  const plain = text
    .normalize("NFKC")
    .replace(/`{3}[^\n]*\n[\s\S]*?(?:`{3}|$)/gu, " ")
    .replace(/"[^"]*"|'[^']*'|`[^`]*`|“[^”]*”|‘[^’]*’/gu, " ");
  return plain.split(/\r\n|[\n\r\u2028\u2029]/u).some((part) => {
    const row = part.trim();
    return (
      !!row &&
      !row.startsWith(">") &&
      (reservation.test(row) ||
        (recurrencePhrase.test(row) && (command.test(row) || abbreviatedReservation.test(row))))
    );
  });
}

function taskKind(text: string): Kind {
  if (/https?:\/\//u.test(text)) return "web";
  if (/수정|고쳐|셀 .+바꿔/u.test(text)) return "modify";
  if (/요약/u.test(text)) return "summary";
  if (/검토/u.test(text)) return "review";
  if (/알림|체크리스트/u.test(text)) return "reminder";
  return "web";
}

interface DraftProps {
  room: string;
  text?: string;
  recurrence?: Recurrence;
  onDone: () => void;
  onCancel: () => void;
}

export function ScheduleDraft({ room, text = "", recurrence, onDone, onCancel }: DraftProps) {
  const path = "/workbench/" + roomPath(room) + "/monitors";
  const formId = useId();
  const cache = useQueryClient();
  const [kind, setKind] = useState<Kind>(() => taskKind(text));
  const [name, setName] = useState("");
  const [instruction, setInstruction] = useState(text);
  const [url, setUrl] = useState(() => text.match(/https?:\/\/[^\s]+/u)?.[0] ?? "");
  const [period, setPeriod] = useState(
    recurrence ? (recurrence.at_time ? "clock" : "interval") : "",
  );
  const [minutes, setMinutes] = useState(recurrence?.interval_minutes ?? 60);
  const [time, setTime] = useState(recurrence?.at_time ?? "");
  const [day, setDay] = useState(recurrence?.weekday?.toString() ?? "");
  const [source, setSource] = useState("");
  const [book, setBook] = useState("");
  const [sheet, setSheet] = useState("");
  const [cell, setCell] = useState("");
  const [valueType, setValueType] = useState("text");
  const [value, setValue] = useState("");
  const [proposal, setProposal] = useState<Proposal>();
  const [error, setError] = useState<unknown>();
  const lock = useRef(false);
  const [busy, setBusy] = useState(false);
  const needsSource = ["review", "summary", "modify"].includes(kind);
  const extractive = kind === "review" || kind === "summary";
  const extraction =
    kind === "summary"
      ? "선택한 자료의 처음 3줄을 요약으로 게시합니다."
      : "선택한 자료의 처음 6줄을 검토용으로 게시합니다.";
  const choices = useWorkbenchData<Source[]>(
    roomPath(room) + "/monitors/task-sources",
    false,
    needsSource,
  );
  const timezone = recurrence?.timezone ?? zone();

  async function act(operation: () => Promise<void>) {
    if (lock.current) return;
    lock.current = true;
    setBusy(true);
    setError(undefined);
    try {
      await operation();
    } catch (error) {
      setError(error);
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }

  function preview(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void act(async () => {
      let parsed: string | number | boolean | null = value;
      if (valueType === "number") {
        parsed = Number(value);
        if (!value.trim() || !Number.isFinite(parsed)) throw new Error("유효한 숫자를 입력하세요.");
      } else if (valueType === "boolean") {
        parsed = value === "true";
      } else if (valueType === "empty") {
        parsed = null;
      }
      setProposal(
        await apiClient.post<Proposal>(path + "/proposals", {
          name: name.trim(),
          url: kind === "web" ? url.trim() : "",
          interval_minutes: period === "interval" ? minutes : 1440,
          timezone,
          at_time: period === "clock" ? time : null,
          weekday: period === "clock" && day ? Number(day) : null,
          task: {
            kind,
            instruction: instruction.trim(),
            source_id: needsSource ? source : null,
            operation: extractive ? "leading_lines" : null,
            change:
              kind === "modify"
                ? { workbook_id: book, sheet, cell: cell.trim().toUpperCase(), value: parsed }
                : null,
          },
        }),
      );
    });
  }

  async function dismissDraft(edit: boolean) {
    await act(async () => {
      if (proposal) await apiClient.delete(path + "/proposals/" + proposal.id);
      if (edit) setProposal(undefined);
      else onCancel();
    });
  }

  return (
    <section className={sectionClass} aria-label="예약 제안">
      <h3 className="text-heading font-semibold">{proposal ? "예약 내용 확인" : "새 예약 제안"}</h3>
      {proposal ? (
        <>
          <p className="text-body break-words">
            {name} · {labels[kind]}
          </p>
          <p className="text-meta text-muted-foreground">
            {period === "interval"
              ? `${minutes}분마다`
              : `${day ? `매주 ${days[Number(day)]}요일` : "매일"} ${time}`}{" "}
            · {timezone}
          </p>
          <p className="text-body break-words whitespace-pre-wrap">{instruction}</p>
          {extractive && <p className="text-body">{extraction} 결과는 이 방에 남습니다.</p>}
          {kind === "web" && <p className={hintClass}>{url}</p>}
          {needsSource && (
            <p className={hintClass}>
              {choices.data?.find((file) => file.id === source)?.filename}
            </p>
          )}
          {kind === "modify" && (
            <p className={hintClass}>
              {choices.data?.find((file) => file.id === book)?.filename} · {sheet}!
              {cell.toUpperCase()} · {valueType === "empty" ? "빈 셀" : value}
            </p>
          )}
          <div className="flex flex-wrap gap-2">
            <Button
              type="button"
              size="decision"
              disabled={busy}
              onClick={() =>
                void act(async () => {
                  await apiClient.post(path + "/proposals/" + proposal.id + "/confirm");
                  await cache.invalidateQueries({ queryKey: ["workbench"] });
                  onDone();
                })
              }
            >
              예약 확정
            </Button>
            <Button
              type="button"
              variant="outline"
              disabled={busy}
              onClick={() => void dismissDraft(true)}
            >
              다시 편집
            </Button>
            <Button
              type="button"
              variant="ghost"
              disabled={busy}
              onClick={() => void dismissDraft(false)}
            >
              취소
            </Button>
          </div>
        </>
      ) : (
        <form className="space-y-3" onSubmit={preview}>
          <label className={fieldClass} htmlFor={formId + "-name"}>
            예약 이름
            <Input
              id={formId + "-name"}
              value={name}
              required
              maxLength={120}
              onChange={(event) => setName(event.target.value)}
            />
          </label>
          <label className={fieldClass}>
            업무
            <select
              className={selectClass}
              value={kind}
              onChange={(event) => setKind(event.target.value as Kind)}
            >
              {Object.entries(labels).map(([key, label]) => (
                <option key={key} value={key}>
                  {label}
                </option>
              ))}
            </select>
          </label>
          <label className={fieldClass}>
            {kind === "reminder" ? "알림 내용" : "예약 메모"}
            <Textarea
              value={instruction}
              required
              maxLength={2048}
              onChange={(event) => setInstruction(event.target.value)}
            />
          </label>
          {kind === "web" && (
            <label className={fieldClass} htmlFor={formId + "-url"}>
              페이지 URL
              <Input
                id={formId + "-url"}
                type="url"
                value={url}
                required
                onChange={(event) => setUrl(event.target.value)}
              />
            </label>
          )}
          {extractive && <p className={hintClass}>{extraction} 결과는 이 방에 남습니다.</p>}
          {needsSource && (
            <label className={fieldClass}>
              자료
              <select
                value={source}
                required
                className={selectClass}
                onChange={(event) => setSource(event.target.value)}
              >
                <option value="">첨부 자료를 선택하세요</option>
                {choices.data
                  ?.filter((file) => file.format === "text")
                  .map((file) => (
                    <option key={file.id} value={file.id}>
                      {file.filename}
                    </option>
                  ))}
              </select>
            </label>
          )}
          {kind === "modify" && (
            <fieldset className="space-y-2 rounded-md border p-3">
              <legend className="text-body px-1">수정할 기존 문서</legend>
              <label className={fieldClass}>
                대상 XLSX
                <select
                  value={book}
                  required
                  className={selectClass}
                  onChange={(event) => setBook(event.target.value)}
                >
                  <option value="">XLSX 선택</option>
                  {choices.data
                    ?.filter((file) => file.format === "workbook")
                    .map((file) => (
                      <option key={file.id} value={file.id}>
                        {file.filename}
                      </option>
                    ))}
                </select>
              </label>
              <div className="grid grid-cols-2 gap-2">
                <label className={fieldClass} htmlFor={formId + "-sheet"}>
                  시트
                  <Input
                    id={formId + "-sheet"}
                    value={sheet}
                    maxLength={31}
                    required
                    onChange={(event) => setSheet(event.target.value)}
                  />
                </label>
                <label className={fieldClass} htmlFor={formId + "-cell"}>
                  셀
                  <Input
                    id={formId + "-cell"}
                    value={cell}
                    placeholder="A1"
                    required
                    pattern="[A-Za-z]{1,3}[1-9][0-9]{0,6}"
                    onChange={(event) => setCell(event.target.value)}
                  />
                </label>
              </div>
              <label className={fieldClass}>
                값 종류
                <select
                  value={valueType}
                  className={selectClass}
                  onChange={(event) => {
                    setValueType(event.target.value);
                    setValue(event.target.value === "boolean" ? "true" : "");
                  }}
                >
                  <option value="text">텍스트</option>
                  <option value="number">숫자</option>
                  <option value="boolean">참·거짓</option>
                  <option value="empty">빈 셀</option>
                </select>
              </label>
              {valueType === "boolean" ? (
                <label className={fieldClass}>
                  새 값
                  <select
                    value={value}
                    className={selectClass}
                    onChange={(event) => setValue(event.target.value)}
                  >
                    <option value="true">참</option>
                    <option value="false">거짓</option>
                  </select>
                </label>
              ) : (
                valueType !== "empty" && (
                  <label className={fieldClass} htmlFor={formId + "-value"}>
                    새 값
                    <Input
                      id={formId + "-value"}
                      value={value}
                      required
                      onChange={(event) => setValue(event.target.value)}
                    />
                  </label>
                )
              )}
              <p className={hintClass}>회차마다 초안을 만들고 문서에서 내용을 검토해 확정합니다.</p>
            </fieldset>
          )}
          <label className={fieldClass}>
            반복 방식
            <select
              className={selectClass}
              required
              value={period}
              onChange={(event) => setPeriod(event.target.value)}
            >
              <option value="">반복 방식 선택</option>
              <option value="interval">분 간격</option>
              <option value="clock">매일 또는 매주</option>
            </select>
          </label>
          {period === "interval" && (
            <label className={fieldClass} htmlFor={formId + "-interval"}>
              분 간격
              <Input
                id={formId + "-interval"}
                type="number"
                value={minutes}
                required
                min={1}
                max={525600}
                onChange={(event) => setMinutes(event.target.valueAsNumber)}
              />
            </label>
          )}
          {period === "clock" && (
            <div className="grid grid-cols-2 gap-2">
              <label className={fieldClass}>
                요일
                <select
                  className={selectClass}
                  value={day}
                  onChange={(event) => setDay(event.target.value)}
                >
                  <option value="">매일</option>
                  {days.map((label, index) => (
                    <option key={label} value={index}>
                      매주 {label}요일
                    </option>
                  ))}
                </select>
              </label>
              <label className={fieldClass} htmlFor={formId + "-time"}>
                시각
                <Input
                  id={formId + "-time"}
                  type="time"
                  value={time}
                  required
                  onChange={(event) => setTime(event.target.value)}
                />
              </label>
            </div>
          )}
          <p className={hintClass}>{timezone}</p>
          <div className="flex gap-2">
            <Button type="submit" size="decision" disabled={busy}>
              예약 미리보기
            </Button>
            <Button
              type="button"
              variant="ghost"
              disabled={busy}
              onClick={() => void dismissDraft(false)}
            >
              취소
            </Button>
          </div>
          <Notice error={needsSource ? choices.error : undefined} />
        </form>
      )}
      <Notice error={error} />
    </section>
  );
}

export function useScheduleComposer() {
  const [draft, setDraft] = useState<{ room: string; text: string; recurrence?: Recurrence }>();
  const [failure, setFailure] = useState<unknown>();
  const [notice, setNotice] = useState("");
  const draftVersion = useRef(0);
  return {
    async intercept(text: string, ensureRoom: () => Promise<string>): Promise<boolean> {
      if (!isScheduleComposerCandidate(text)) return false;
      if (draft) {
        setNotice("열려 있는 예약 제안을 먼저 확정하거나 취소하세요.");
        return true;
      }
      const version = ++draftVersion.current;
      setFailure(undefined);
      setNotice("");
      try {
        const room = await ensureRoom();
        const reply = await apiClient.post<Intent>(
          "/workbench/" + roomPath(room) + "/monitors/schedule-detection",
          { text, timezone: zone() },
        );
        if (reply.status === "ordinary") return false;
        if (version === draftVersion.current)
          setDraft({ room, text, recurrence: reply.recurrence ?? undefined });
      } catch (error) {
        if (version === draftVersion.current) setFailure(error);
      }
      return true;
    },
    card: (
      <>
        {draft && (
          <ScheduleDraft
            key={draftVersion.current}
            {...draft}
            onCancel={() => setDraft(undefined)}
            onDone={() => {
              setDraft(undefined);
              setNotice("POOKA에 예약을 등록했습니다.");
            }}
          />
        )}
        <Notice error={failure} />
        {notice && (
          <p role="status" className={hintClass}>
            {notice}
          </p>
        )}
      </>
    ),
  };
}
