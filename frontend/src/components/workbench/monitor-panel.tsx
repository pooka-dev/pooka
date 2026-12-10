"use client";

import { MonitorBrowserSelect, type MonitorBrowser } from "./monitor-browser";
import { useAuthStore } from "@/stores";
import { CaptchaPolicy } from "./captcha-policy";
import { useWorkspaceText } from "@/lib/workspace-copy";
import { SavedPages } from "./saved-pages";
import { PublicSearch } from "./public-search";
import { ScheduleDraft } from "./schedule-proposal";
import { useEffect, useId, useRef, useState } from "react";
import type { AttentionItem } from "./attention";
import { Button } from "@/components/ui/button";
import { ConfirmDialog } from "@/components/ui/confirm-dialog";
import { Textarea } from "@/components/ui/textarea";
import { Input } from "@/components/ui/input";
import { apiClient } from "@/lib/api-client";
import { NoticeManagement } from "./notice-management";
import { NoticeRun } from "./notice-run";
import { RunChecklist } from "./run-checklist";
import { VisitScreenshot } from "./visit-screenshot";
import type {
  MonitorResponseScope,
  PromptEngine,
  RunChecklistItem,
  ScheduleDraftContextRead,
  ScheduleTaskKind,
  FixedNoticeCell, NoticeScope, NoticeReview,
} from "@/lib/schedule/contract";
import { describeScheduleStatus } from "@/lib/schedule/status";
import { formatRunTime, monitorStatusGuidance, monitorStatusLabel } from "./monitor-status";
import {
  Notice,
  WorkbenchStatus,
  checkboxClass,
  disclosureClass,
  orderedRuntimes,
  fieldClass,
  hintClass,
  roomPath,
  safeLink,
  sectionClass,
  selectClass,
  useWorkbenchAction,
  useWorkbenchData,
} from "./shared";
import { useRuntimeDoctor } from "@/domain/runtime/use-runtime-doctor";

interface RuleForm {
  name: string;
  url: string;
  selector: string;
  browser?: MonitorBrowser;
  skip_captcha?: boolean;
  keep_screenshots?: boolean;
  at_time?: string | null;
  weekday?: number | null;
  task?: {
    kind: ScheduleTaskKind;
    instruction: string;
    items?: string[];
    source_id?: string | null;
    source_file_ids?: string[];
    monitor_rule_ids?: string[];
    change?: FixedNoticeCell | null;
    notice_scope?: NoticeScope;
  } | null;
  summary_engine?: string;
  prompt_engine?: PromptEngine | null;
  prompt_model?: string | null;
  prompt_effort?: string | null;
  allow_external?: boolean;
  account?: string | null;
  response_scope?: MonitorResponseScope | null;
  interval_minutes: number;
  timezone: string;
}
interface Rule extends RuleForm {
  id: string;
  enabled: boolean;
  next_due: string | null;
  last_status: string | null;
  active_id?: string | null;
  missed_count: number;
}
interface History {
  notice_review?:NoticeReview|null;
  id: string;
  status: string;
  created_at: string;
  summary: string;
  source_url: string;
  source_file_id?: string | null;
  screenshot_file_id?: string | null;
  screenshot_expires_at?: string | null;
  screenshot_status?: string | null;
  checkpoint?: string | null;
  document_run_id?: string | null;
  checklist?: RunChecklistItem[];
}
type UseSource = (id: string, name: string) => void;
type OpenDocument = (runId: string) => void;
const checkpointLabels: Record<string, string> = {
  queued: "예약 대기",
  running: "실행 시작",
  removed: "건너뜀",
  "browser-captcha": "CAPTCHA 확인",
  "browser-login": "브라우저 로그인",
  "room-task": "방 자료 처리",
  "prompt-run": "프롬프트 실행",
  collected: "자료 읽기",
  published: "결과 저장",
};

function MonitorRunStatus({ code, live }: { code: string; live?: boolean }) {
  const ui = useWorkspaceText();
  const tone = code === "FAILED" ? "danger" : describeScheduleStatus(code).tone;
  return (
    <WorkbenchStatus live={live} tone={tone}>
      {ui(monitorStatusLabel(code))}
    </WorkbenchStatus>
  );
}

function MonitorForm({
  rule,
  path,
  saved,
}: {
  rule?: Rule;
  path: string;
  saved: () => Promise<unknown>;
}) {
  const ui = useWorkspaceText();
  const formId = useId();
  const doctor = useRuntimeDoctor();

  const preferred = useAuthStore(state => state.user?.monitor_browser ?? "ego-lite");
  const [form, setForm] = useState<RuleForm>(() => ({
    name: rule?.name ?? "",
    url: rule?.url ?? "",
    browser: rule?.browser ?? preferred,
    skip_captcha: rule?.skip_captcha ?? false,
    keep_screenshots: rule?.keep_screenshots ?? true,
    selector: rule?.selector ?? "main",
    at_time: rule?.at_time ?? null,
    weekday: rule?.weekday ?? null,
    summary_engine: rule?.summary_engine ?? "diff",
    allow_external: false,
    response_scope: rule?.response_scope ?? null,
    interval_minutes: rule?.interval_minutes ?? 60,
    timezone: rule?.timezone ?? (Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC"),
  }));
  const summaryEngines = orderedRuntimes(doctor.data, "web").filter(
    (r) => r.protected && (r.available || r.id === form.summary_engine),
  );
  const recommended = summaryEngines.find((r) => r.available);
  const external = ["managed", "claude-managed", "company"].includes(form.summary_engine ?? "");
  const destinations = useWorkbenchData<Record<string, string>>(
    path.slice("/workbench/".length).split("/monitors")[0] + "/monitors/external-destinations",
    false,
    external,
  );
  const destination = destinations.data?.[form.summary_engine ?? ""];

  const action = useWorkbenchAction(saved);
  const proposalAction = useWorkbenchAction(() => {});
  const [accepted, setAccepted] = useState<{ id: string }>();
  const [yaml, setYaml] = useState("");
  const preview = useWorkbenchAction(() => {});

  if (accepted) {
    const proposalPath = path + "/proposals/" + accepted.id;
    return (
      <section data-unsaved-draft="true" className={sectionClass} aria-label={ui("예약 내용 확인")}>
        <h4 className="text-body font-semibold">{form.name}</h4>
        <p className={hintClass}>
          {form.browser === "chrome" ? "Chrome" : "ego lite"} · {form.url} · {form.selector}
        </p>
        <p className={hintClass}>
          {ui(form.skip_captcha ? "CAPTCHA가 나타나면 이번 회차를 건너뜁니다." : "CAPTCHA가 나타나면 직접 풀 때까지 기다립니다.")}
        </p>
        <p className={hintClass}>
          {ui(form.keep_screenshots !== false ? "방문 화면을 가림 처리해 기기에 7일 보관합니다(외부 미전송)." : "이 예약에서는 방문 화면을 저장하지 않습니다.")}
        </p>
        <p className={hintClass}>
          {form.at_time
            ? (form.weekday == null
                ? ui("매일")
                : ("" + ui("매주") + " ") + [ui("월"), ui("화"), ui("수"), ui("목"), ui("금"), ui("토"), ui("일")][form.weekday] + ui("요일")) +
              " " +
              form.at_time
            : form.interval_minutes + ui("분마다")}{" "}
          · {form.timezone}
        </p>
        {form.response_scope && (
          <p className={hintClass}>
            {form.response_scope.path} · {form.response_scope.field}
            {form.response_scope.account_field && (
              <> · {form.response_scope.account_field} = {form.account}</>
            )}
          </p>
        )}
        {form.allow_external && (
          <p className={hintClass}>{ui("규칙 시간대의 오늘, 검사한 변경분을 {0}으로 전송합니다.", [destination])}
          </p>
        )}
        <div className="flex flex-wrap gap-2">
          <Button
            size="decision"
            disabled={action.isPending || proposalAction.isPending}
            onClick={() => action.mutate(() => apiClient.post(proposalPath + "/confirm"))}
          >{ui("예약 확정")}
          </Button>
          <Button
            variant="outline"
            disabled={action.isPending || proposalAction.isPending}
            onClick={() =>
              proposalAction.mutate(async () => {
                await apiClient.delete(proposalPath);
                setAccepted(undefined);
              })
            }
          >{ui("다시 편집")}
          </Button>
        </div>
        <Notice error={action.error ?? proposalAction.error} />
      </section>
    );
  }

  return (
    <form
      data-unsaved-draft="true"
      className="mt-3 space-y-3"
      onSubmit={(e) => {
        e.preventDefault();
        const body = {
          ...form,
          interval_minutes: form.at_time != null ? 1440 : form.interval_minutes,
          external_consent_destination: form.allow_external ? destination : null,
        };
        if (rule) action.mutate(() => apiClient.patch(path, body));
        else
          proposalAction.mutate(async () => {
            setAccepted(await apiClient.post<{ id: string }>(path + "/proposals", body));
          });
      }}
    >
      <SavedPages
        form={form}
        onSelectPage={(page) =>
          setForm((prev) => ({
            ...prev,
            name: page.name,
            url: page.url,
            selector: page.selector,
            response_scope: null,
            allow_external: false,
          }))
        }
      />
      {!rule && (
        <PublicSearch
          path={path}
          select={(row) =>
            setForm((prev) => ({
              ...prev,
              name: row.title,
              url: row.url,
              response_scope: null,
              allow_external: false,
            }))
          }
        />
      )}
      {!rule && (
        <details>
          <summary className={disclosureClass}>{ui("YAML 설정 가져오기")}</summary>
          <Textarea
            aria-label={ui("예약 YAML")}
            className="mt-2 font-mono text-body"
            value={yaml}
            onChange={(e) => setYaml(e.target.value)}
            placeholder={
              `Task:\n  name: ${ui("포털 공지")}\n  url: https://example.org/notices\n  selector: main\n  skill: ego-browser\nSkill:\n  name: ego-browser\nTrigger:\n  task: ${ui("포털 공지")}\n  interval_minutes: 60\n  timezone: Asia/Seoul`
            }
          />
          <Button
            type="button"
            size="sm"
            variant="outline"
            className="mt-2"
            disabled={!yaml.trim() || preview.isPending}
            onClick={() =>
              preview.mutate(async () =>
                setForm({
                  ...(await apiClient.post<RuleForm>(path + "/preview", { content: yaml })),
                  allow_external: false,
                }),
              )
            }
          >{ui("설정 미리보기")}
          </Button>
          <Notice error={preview.error} />
        </details>
      )}
      <div className="space-y-1">
        <label htmlFor={formId + "-keep-screenshots"} className="text-body flex items-start gap-2">
          <input
            id={formId + "-keep-screenshots"}
            type="checkbox"
            className={checkboxClass}
            checked={form.keep_screenshots ?? true}
            onChange={(e) => setForm({ ...form, keep_screenshots: e.target.checked })}
          />
          {ui("방문 화면 7일 로컬 보관")}
        </label>
        <p className={hintClass}>
          {ui("허용한 영역만 개인정보를 가려 기기에 7일 보관하며 외부로 보내지 않습니다.")}
        </p>
      </div>
      <label className={fieldClass}>{ui("변경 요약 실행기")}
        <select
          className={selectClass}
          value={form.summary_engine ?? "diff"}
          onChange={(e) =>
            setForm({ ...form, summary_engine: e.target.value, allow_external: false })
          }
        >
          <option value="diff">{ui("로컬 변경 비교")}</option>
          {summaryEngines.map((r) => (
            <option value={r.id} key={r.id}>
              {r.label}
              {r.id === recommended?.id ? (" " + ui("· 웹 우선순위 1순위") + "") : ""}
            </option>
          ))}
        </select>
      </label>
      {external && (
        <label className="text-body flex items-start gap-2">
          <input
            required
            type="checkbox"
            className={checkboxClass}
            disabled={!destination}
            checked={form.allow_external ?? false}
            onChange={(e) => setForm({ ...form, allow_external: e.target.checked })}
          />{" "}
          {destination
            ? ui("규칙 시간대의 오늘, 이 범위에서 검사한 변경분을 {0}으로 전송하는 데 동의합니다.", [destination])
            : ui("검증 가능한 외부 요약 주소를 찾을 수 없습니다.")}
        </label>
      )}
      <MonitorBrowserSelect value={form.browser ?? preferred} onChange={(browser) => setForm({ ...form, browser, allow_external: false })} />
      <CaptchaPolicy skip={form.skip_captcha ?? false} onChange={(skip_captcha) => setForm({ ...form, skip_captcha })} />
      <label htmlFor={formId + "-0"} className={fieldClass}>{ui("페이지 이름")}
        <Input
          id={formId + "-0"}
          required
          maxLength={100}
          value={form.name}
          onChange={(e) => setForm({ ...form, name: e.target.value })}
        />
      </label>
      <label htmlFor={formId + "-1"} className={fieldClass}>{ui("주소")}
        <Input
          id={formId + "-1"}
          required
          type="url"
          pattern="https?://.+"
          placeholder="https://…"
          value={form.url}
          onChange={(e) => setForm({ ...form, allow_external: false, url: e.target.value })}
        />
      </label>
      <details>
        <summary className={disclosureClass}>{ui("같은 사이트의 JSON 응답 필드 읽기")}</summary>
        <label htmlFor={formId + "-response-path"} className={fieldClass}>{ui("응답 경로")}
          <Input
            id={formId + "-response-path"}
            placeholder="/api/notices"
            value={form.response_scope?.path ?? ""}
            onChange={(e) =>
              setForm({
                ...form,
                allow_external: false,
                response_scope: e.target.value
                  ? {
                      ...form.response_scope,
                      path: e.target.value,
                      field: form.response_scope?.field ?? "",
                    }
                  : null,
              })
            }
          />
        </label>
        {form.response_scope && (
          <label htmlFor={formId + "-field-path"} className={fieldClass}>{ui("저장할 필드")}
            <Input
              id={formId + "-field-path"}
              required
              placeholder="notices[].title"
              value={form.response_scope.field}
              onChange={(e) =>
                setForm({
                  ...form,
                  allow_external: false,
                  response_scope: { ...form.response_scope!, field: e.target.value },
                })
              }
            />
          </label>
        )}
      </details>
      <label htmlFor={formId + "-2"} className={fieldClass}>{ui("읽을 범위 (CSS 선택자)")}
        <Input
          id={formId + "-2"}
          required
          maxLength={200}
          placeholder="main"
          aria-describedby={formId + "-canvas-help"}
          value={form.selector}
          onChange={(e) => setForm({ ...form, allow_external: false, selector: e.target.value })}
        />
      </label>
      <p className={hintClass} id={formId + "-canvas-help"}>
        <code>canvas#notice</code>{ui("로 지정하면 해당 캔버스만 로컬 OCR로 읽고 원본 이미지는 폐기합니다.")}
      </p>
      <label className={fieldClass}>{ui("실행 방식")}
        <select
          className={selectClass}
          value={form.at_time != null ? (form.weekday != null ? "weekly" : "daily") : "interval"}
          onChange={(e) =>
            setForm({
              ...form,
              at_time: e.target.value === "interval" ? null : form.at_time || "09:00",
              weekday: e.target.value === "weekly" ? 0 : null,
            })
          }
        >
          <option value="interval">{ui("분 간격")}</option>
          <option value="daily">{ui("매일")}</option>
          <option value="weekly">{ui("매주")}</option>
        </select>
      </label>
      {form.at_time != null && (
        <label className={fieldClass} htmlFor={formId + "-time"}>{ui("실행 시각")}
          <Input
            id={formId + "-time"}
            type="time"
            required
            value={form.at_time}
            onChange={(e) => setForm({ ...form, at_time: e.target.value })}
          />
        </label>
      )}
      {form.weekday != null && (
        <label className={fieldClass}>{ui("요일")}
          <select
            className={selectClass}
            value={form.weekday}
            onChange={(e) => setForm({ ...form, weekday: Number(e.target.value) })}
          >
            {[ui("월"), ui("화"), ui("수"), ui("목"), ui("금"), ui("토"), ui("일")].map((day, index) => (
              <option value={index} key={day}>
                {ui("{0}요일", [ui(day)])}
              </option>
            ))}
          </select>
        </label>
      )}
      <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,9rem),1fr))] gap-2">
        {form.at_time == null && (
          <label htmlFor={formId + "-3"} className={fieldClass}>{ui("주기 (분)")}
            <Input
              id={formId + "-3"}
              type="number"
              required
              min="1"
              max="525600"
              step="1"
              value={form.interval_minutes || ""}
              onChange={(e) => setForm({ ...form, interval_minutes: Number(e.target.value) })}
            />
          </label>
        )}
        <label htmlFor={formId + "-4"} className={fieldClass}>{ui("시간대")}
          <Input
            id={formId + "-4"}
            required
            placeholder="Asia/Seoul"
            value={form.timezone}
            onChange={(e) => setForm({ ...form, timezone: e.target.value })}
          />
        </label>
      </div>
      <Button
        size="decision"
        disabled={action.isPending || proposalAction.isPending || (external && !destination)}
        type="submit"
      >
        {rule ? ui("변경 저장") : ui("예약 추가")}
      </Button>
      <Notice error={action.error ?? proposalAction.error} />
    </form>
  );
}

function RunHistory({
  path,
  timezone, rule, targetId, refreshRule,
  onUseSource,
  onOpenDocument,
}: {
  path: string;
  timezone:string; rule:Rule; targetId?:string; refreshRule:()=>Promise<unknown>;
  onUseSource: UseSource;
  onOpenDocument: OpenDocument;
}) {
  const ui = useWorkspaceText();
  const history = useWorkbenchData<History[]>(path + "/history", 5000, !targetId);
  const occurrence = useWorkbenchData<History>(path.slice(0,path.lastIndexOf("/"))+"/runs/"+targetId, 5000, Boolean(targetId));
  const query = targetId ? occurrence : history;
  const rows = targetId ? (occurrence.data?[occurrence.data]:[]) : history.data;

  return (
    <div className="text-body space-y-2">
      <Notice error={query.error} />
      {query.isError && (
        <Button type="button" size="sm" variant="outline" onClick={() => void query.refetch()}>{ui("실행 기록 다시 조회")}
        </Button>
      )}
      {query.isPending && <p>{ui("기록 조회 중…")}</p>}
      {rows?.length === 0 && <p>{ui("실행 기록이 없습니다.")}</p>}
      <ol className="divide-y">
        {rows?.map((h) => (
          <li key={h.id} className="space-y-1 py-2">
            <div className="flex flex-wrap items-center gap-2">
              <MonitorRunStatus code={h.status} />
              <time dateTime={h.created_at} className={hintClass}>
                {formatRunTime(h.created_at, timezone, ui.locale)}
              </time>
            </div>
            {h.status === "CHECKLIST_POSTED" && h.checklist?.length ? (
              <RunChecklist
                path={"/workbench/" + path + "/runs/" + h.id + "/checklist"}
                items={h.checklist}
                refresh={query.refetch}
              />
            ) : h.summary && !h.notice_review?.reason ? (
              <p className="wrap-anywhere whitespace-pre-wrap">{h.summary}</p>
            ) : (
              monitorStatusGuidance(h.status, rule.task?.kind) && (
                <p className={hintClass}>{ui(monitorStatusGuidance(h.status, rule.task?.kind) ?? "")}</p>
              )
            )}
            {h.notice_review && rule.task?.notice_scope && <NoticeRun key={h.id+h.notice_review.version} review={h.notice_review} scope={rule.task.notice_scope} rulePath={"/workbench/"+path} status={h.status} path={"/workbench/"+path+"/runs/"+h.id} refresh={()=>Promise.all([query.refetch(),refreshRule()])} enabled={rule.enabled}/>}
            {h.checkpoint && (
              <p className={hintClass}>{ui("마지막 단계 ·")} {ui(checkpointLabels[h.checkpoint] ?? h.checkpoint)}
              </p>
            )}
            {h.document_run_id && !["NOTICE_CONFIRMATION_REQUIRED","NOTICE_SUPERSEDED"].includes(h.status) && (
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => onOpenDocument(h.document_run_id!)}
              >{ui("문서 변경 내역 열기")}
              </Button>
            )}
            {safeLink(h.source_url) && (
              <a
                className="text-link mr-3 underline underline-offset-2"
                target="_blank"
                rel="noreferrer"
                href={safeLink(h.source_url)}
              >{ui("출처 열기")}
              </a>
            )}
            {h.source_file_id && (
              <Button
                size="sm"
                variant="outline"
                onClick={() =>
                  onUseSource(
                    h.source_file_id!,
                    (h.source_url ? ui("웹 수집") : ui("방 자료")) +
                      " · " +
                      formatRunTime(h.created_at, timezone, ui.locale),
                  )
                }
              >{ui("문서 근거로 사용")}
              </Button>
            )}
            <VisitScreenshot
              monitorsPath={path.slice(0, path.lastIndexOf("/"))}
              runId={h.id}
              screenshotFileId={h.screenshot_file_id}
              expiresAt={h.screenshot_expires_at}
              status={h.screenshot_status}
              refresh={query.refetch}
            />
          </li>
        ))}
      </ol>
    </div>
  );
}

const promptEngineLabels: Record<PromptEngine, { label: string; destination: string | null }> = {
  claude: { label: "Claude Code", destination: "Claude Code (Anthropic)" },
  codex: { label: "Codex CLI", destination: "Codex (OpenAI)" },
  agy: { label: "Antigravity CLI", destination: "Antigravity CLI (Google)" },
  local: { label: "로컬 모델", destination: null },
};

function PromptRuleEditForm({
  roomId,
  rule,
  path,
  saved,
}: {
  roomId: string;
  rule: Rule;
  path: string;
  saved: () => Promise<unknown>;
}) {
  const ui = useWorkspaceText();
  const formId = useId();
  const [name, setName] = useState(rule.name);
  const [instruction, setInstruction] = useState(rule.task?.instruction ?? "");
  const [engine, setEngine] = useState<PromptEngine>(rule.prompt_engine ?? "claude");
  const [model, setModel] = useState(rule.prompt_model ?? "");
  const [effort, setEffort] = useState(rule.prompt_effort ?? "");
  const [allowExternal, setAllowExternal] = useState(false);
  const [fileIds, setFileIds] = useState<string[]>(rule.task?.source_file_ids ?? []);
  const [webRuleIds, setWebRuleIds] = useState<string[]>(rule.task?.monitor_rule_ids ?? []);
  const [atTime, setAtTime] = useState<string | null>(rule.at_time ?? null);
  const [weekday, setWeekday] = useState<number | null>(rule.weekday ?? null);
  const [intervalMinutes, setIntervalMinutes] = useState(rule.interval_minutes);
  const [timezone, setTimezone] = useState(rule.timezone);
  const [context, setContext] = useState<ScheduleDraftContextRead>();
  const [contextLoading, setContextLoading] = useState(true);
  const [contextError, setContextError] = useState<unknown>();
  const [contextAttempt, setContextAttempt] = useState(0);
  const action = useWorkbenchAction(saved);

  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    setContextLoading(true);
    setContextError(undefined);
    void apiClient
      .post<ScheduleDraftContextRead>(
        "/workbench/" + roomPath(roomId) + "/monitors/schedule-draft-context",
        { text: "", attachment_ids: [] },
        { signal: controller.signal },
      )
      .then((data) => {
        if (active) setContext(data);
      })
      .catch((reason) => {
        if (active && !controller.signal.aborted) setContextError(reason);
      })
      .finally(() => {
        if (active) setContextLoading(false);
      });
    return () => {
      active = false;
      controller.abort();
    };
  }, [roomId, contextAttempt]);

  const runners = context?.runners ?? [];
  const selectedRunner = runners.find((item) => item.engine === engine);
  const external = engine !== "local";
  const destination = selectedRunner?.destination ?? promptEngineLabels[engine].destination;
  const models = selectedRunner?.models ?? [];
  const matchedModel = model ? models.find((item) => item.id === model) : undefined;
  const unlistedModel = Boolean(model && models.length > 0 && !matchedModel);
  const defaultModel =
    (selectedRunner?.model ? models.find((item) => item.id === selectedRunner.model) : undefined) ??
    models[0];
  const selectedModel = matchedModel ?? (model ? undefined : defaultModel);
  const efforts = engine === "local" ? [] : (selectedModel?.efforts ?? []);
  const effectiveModel = model || (defaultModel?.id ?? "");
  const effectiveEffort =
    engine === "local"
      ? ""
      : efforts.length
        ? (efforts.includes(effort)
            ? effort
            : (selectedModel?.default_effort ?? efforts[0] ?? ""))
        : effort;
  const knownSourceIds = new Set((context?.sources ?? []).map((item) => item.id));
  const missingFileIds = context ? fileIds.filter((id) => !knownSourceIds.has(id)) : [];
  const missingWebRuleIds = context ? webRuleIds.filter((id) => !knownSourceIds.has(id)) : [];
  const hasSourcesSection =
    (context?.sources.length ?? 0) > 0 || missingFileIds.length > 0 || missingWebRuleIds.length > 0;

  return (
    <form
      data-unsaved-draft="true"
      className="mt-3 space-y-3"
      onSubmit={(event) => {
        event.preventDefault();
        if (external && !allowExternal) return;
        action.mutate(() =>
          apiClient.patch(path, {
            name: name.trim(),
            prompt_engine: engine,
            prompt_model: effectiveModel || null,
            prompt_effort: engine === "local" ? null : effectiveEffort || null,
            allow_external: external && allowExternal,
            external_consent_destination: external && allowExternal ? destination : null,
            interval_minutes: atTime !== null ? 1440 : intervalMinutes,
            timezone,
            at_time: atTime,
            weekday,
            task: {
              kind: "prompt",
              instruction: instruction.trim(),
              source_file_ids: fileIds,
              monitor_rule_ids: webRuleIds,
            },
          }),
        );
      }}
    >
      {contextLoading && <p className={hintClass}>{ui("실행기와 방 자료를 확인하는 중…")}</p>}
      <Notice error={contextError} />
      {Boolean(contextError) && (
        <Button
          type="button"
          size="sm"
          variant="outline"
          onClick={() => setContextAttempt((n) => n + 1)}
        >
          {ui("다시 시도")}
        </Button>
      )}
      <label htmlFor={formId + "-name"} className={fieldClass}>
        {ui("예약 이름")}
        <Input
          id={formId + "-name"}
          required
          maxLength={120}
          value={name}
          onChange={(e) => setName(e.target.value)}
        />
      </label>
      <label htmlFor={formId + "-prompt"} className={fieldClass}>
        {ui("실행할 프롬프트")}
        <Textarea
          id={formId + "-prompt"}
          required
          rows={4}
          maxLength={8000}
          value={instruction}
          onChange={(e) => setInstruction(e.target.value)}
        />
      </label>
      <label htmlFor={formId + "-engine"} className={fieldClass}>
        {ui("프롬프트 실행기")}
        <select
          id={formId + "-engine"}
          className={selectClass}
          value={engine}
          onChange={(e) => {
            const next = e.target.value as PromptEngine;
            setEngine(next);
            setAllowExternal(false);
            const runner = runners.find((item) => item.engine === next);
            const nextModel = runner?.model ?? runner?.models[0]?.id ?? "";
            const modelObj =
              runner?.models.find((item) => item.id === nextModel) ?? runner?.models[0];
            setModel(nextModel);
            setEffort(
              next === "local"
                ? ""
                : (runner?.default_effort ?? modelObj?.default_effort ?? modelObj?.efforts[0] ?? ""),
            );
          }}
        >
          {(["claude", "codex", "agy", "local"] as PromptEngine[]).map((id) => {
            const found = runners.find((item) => item.engine === id);
            return (
              <option key={id} value={id}>
                {ui(found?.label ?? promptEngineLabels[id].label)}
                {id === "local" ? ` (${ui("기기 내")})` : ""}
                {found && !found.available ? ` · ${ui("연결 필요")}` : ""}
              </option>
            );
          })}
        </select>
      </label>
      {selectedRunner && !selectedRunner.available && (
        <p className="text-meta text-status-warning">{ui(selectedRunner.detail)}</p>
      )}
      {models.length > 0 && (
        <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,9rem),1fr))] gap-2">
          <label htmlFor={formId + "-model"} className={fieldClass}>
            {ui("모델")}
            <select
              id={formId + "-model"}
              className={selectClass}
              value={effectiveModel}
              onChange={(e) => {
                const nextModel = e.target.value;
                setModel(nextModel);
                const modelObj = models.find((item) => item.id === nextModel);
                if (modelObj && (!effort || !modelObj.efforts.includes(effort))) {
                  setEffort(modelObj.default_effort ?? modelObj.efforts[0] ?? "");
                }
              }}
            >
              {unlistedModel && <option value={model}>{model}</option>}
              {models.map((item) => (
                <option key={item.id} value={item.id}>
                  {item.label}
                </option>
              ))}
            </select>
          </label>
          {efforts.length > 0 && (
            <label htmlFor={formId + "-effort"} className={fieldClass}>
              {ui("노력 수준")}
              <select
                id={formId + "-effort"}
                className={selectClass}
                value={effectiveEffort}
                onChange={(e) => setEffort(e.target.value)}
              >
                {efforts.map((level) => (
                  <option key={level} value={level}>
                    {level}
                  </option>
                ))}
              </select>
            </label>
          )}
        </div>
      )}
      {hasSourcesSection && (
        <details
          open={missingFileIds.length > 0 || missingWebRuleIds.length > 0}
          className="rounded-md border p-2"
        >
          <summary className={disclosureClass}>
            {ui("함께 참고할 이 방의 자료")} ({fileIds.length + webRuleIds.length})
          </summary>
          <div className="mt-2 space-y-2">
            {missingFileIds.map((id) => {
              const boxId = `${formId}-missing-f-${id}`;
              return (
                <label key={id} htmlFor={boxId} className="text-body text-status-warning flex items-start gap-2">
                  <input
                    id={boxId}
                    type="checkbox"
                    className={checkboxClass}
                    checked
                    onChange={() => setFileIds((prev) => prev.filter((entry) => entry !== id))}
                  />
                  <span className="min-w-0 wrap-anywhere">
                    {ui("삭제된 자료 ({0})", [id.slice(0, 8)])}
                  </span>
                </label>
              );
            })}
            {missingWebRuleIds.map((id) => {
              const boxId = `${formId}-missing-w-${id}`;
              return (
                <label key={id} htmlFor={boxId} className="text-body text-status-warning flex items-start gap-2">
                  <input
                    id={boxId}
                    type="checkbox"
                    className={checkboxClass}
                    checked
                    onChange={() => setWebRuleIds((prev) => prev.filter((entry) => entry !== id))}
                  />
                  <span className="min-w-0 wrap-anywhere">
                    {ui("삭제된 자료 ({0})", [id.slice(0, 8)])}
                  </span>
                </label>
              );
            })}
            {(context?.sources ?? []).map((item) => {
              const checked =
                item.kind === "file" ? fileIds.includes(item.id) : webRuleIds.includes(item.id);
              const unbaselined = item.kind === "web_rule" && item.has_baseline === false;
              const disabled =
                (!checked &&
                  (item.kind === "file" ? fileIds.length >= 5 : webRuleIds.length >= 3)) ||
                (!checked && unbaselined);
              const boxId = `${formId}-s-${item.id}`;
              return (
                <label key={item.id} htmlFor={boxId} className="text-body flex items-start gap-2">
                  <input
                    id={boxId}
                    type="checkbox"
                    className={checkboxClass}
                    checked={checked}
                    disabled={disabled}
                    onChange={() =>
                      item.kind === "file"
                        ? setFileIds((prev) =>
                            prev.includes(item.id)
                              ? prev.filter((id) => id !== item.id)
                              : prev.length < 5
                                ? [...prev, item.id]
                                : prev,
                          )
                        : setWebRuleIds((prev) =>
                            prev.includes(item.id)
                              ? prev.filter((id) => id !== item.id)
                              : prev.length < 3
                                ? [...prev, item.id]
                                : prev,
                          )
                    }
                  />
                  <span className="min-w-0 wrap-anywhere">
                    {item.label}
                    {unbaselined && (
                      <span className="text-meta text-muted-foreground block">
                        {ui("첫 수집 전")}
                      </span>
                    )}
                  </span>
                </label>
              );
            })}
          </div>
        </details>
      )}
      {external && (
        <label htmlFor={formId + "-consent"} className="text-body flex items-start gap-2">
          <input
            id={formId + "-consent"}
            type="checkbox"
            required
            disabled={!destination}
            className={checkboxClass}
            checked={allowExternal}
            onChange={(e) => setAllowExternal(e.target.checked)}
          />
          {ui(
            "규칙 시간대의 오늘, 가명처리한 프롬프트와 선택한 자료를 {0}으로 전송하는 데 동의합니다.",
            [destination ?? ""],
          )}
        </label>
      )}
      <label className={fieldClass}>
        {ui("실행 방식")}
        <select
          className={selectClass}
          value={atTime !== null ? (weekday != null ? "weekly" : "daily") : "interval"}
          onChange={(e) => {
            setAtTime(e.target.value === "interval" ? null : atTime || "09:00");
            setWeekday(e.target.value === "weekly" ? 0 : null);
          }}
        >
          <option value="interval">{ui("분 간격")}</option>
          <option value="daily">{ui("매일")}</option>
          <option value="weekly">{ui("매주")}</option>
        </select>
      </label>
      {atTime !== null && (
        <label className={fieldClass} htmlFor={formId + "-time"}>
          {ui("실행 시각")}
          <Input
            id={formId + "-time"}
            type="time"
            required
            value={atTime}
            onChange={(e) => setAtTime(e.target.value)}
          />
        </label>
      )}
      {weekday != null && (
        <label className={fieldClass}>
          {ui("요일")}
          <select
            className={selectClass}
            value={weekday}
            onChange={(e) => setWeekday(Number(e.target.value))}
          >
            {[ui("월"), ui("화"), ui("수"), ui("목"), ui("금"), ui("토"), ui("일")].map(
              (day, index) => (
                <option value={index} key={day}>
                  {ui("{0}요일", [ui(day)])}
                </option>
              ),
            )}
          </select>
        </label>
      )}
      <div className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,9rem),1fr))] gap-2">
        {atTime === null && (
          <label htmlFor={formId + "-interval"} className={fieldClass}>
            {ui("주기 (분)")}
            <Input
              id={formId + "-interval"}
              type="number"
              required
              min="1"
              max="525600"
              step="1"
              value={intervalMinutes || ""}
              onChange={(e) => setIntervalMinutes(Number(e.target.value))}
            />
          </label>
        )}
        <label htmlFor={formId + "-tz"} className={fieldClass}>
          {ui("시간대")}
          <Input
            id={formId + "-tz"}
            required
            placeholder="Asia/Seoul"
            value={timezone}
            onChange={(e) => setTimezone(e.target.value)}
          />
        </label>
      </div>
      <Button
        size="decision"
        disabled={action.isPending || (external && !destination)}
        type="submit"
      >
        {ui("변경 저장")}
      </Button>
      <Notice error={action.error} />
    </form>
  );
}

function BlockedConsent({
  rule, run, path, refresh,
}: { rule: Rule; run: string; path: string; refresh: () => Promise<unknown> }) {
  const ui = useWorkspaceText();
  const isPrompt = rule.task?.kind === "prompt";
  const engine = isPrompt ? rule.prompt_engine : rule.summary_engine;
  const destinations = useWorkbenchData<Record<string, string>>(
    path.slice("/workbench/".length).replace(/\/[^/]+$/, "/external-destinations"),
  );
  const destination = engine && destinations.data?.[engine];
  const action = useWorkbenchAction(refresh);
  return (
    <section className="bg-status-warning/10 rounded-card text-body space-y-2 p-3">
      {action.isSuccess ? (
        <p role="status">{ui("오늘의 전송 동의를 저장했습니다. 새 실행은 예약 목록에서 시작할 수 있습니다.")}</p>
      ) : (
        <>
          <p>
            {isPrompt
              ? ui("규칙 시간대의 오늘, 가명처리한 프롬프트와 선택한 자료를 {0}로 보내도록 허용합니다.", [
                  destination || ui("확인된 목적지"),
                ])
              : ui("규칙 시간대의 오늘, 검사한 변경분을 {0}로 보내도록 허용합니다.", [
                  destination || ui("확인된 목적지"),
                ])}
          </p>
          {isPrompt ? (
            <p className={hintClass}>
              {ui("프롬프트")} · {(rule.task?.instruction ?? "").slice(0, 120)}
            </p>
          ) : (
            <p className={hintClass}>
              {ui("읽기 범위 ·")} {rule.selector}
              {rule.response_scope ? ` · ${rule.response_scope.path} · ${rule.response_scope.field}` : ""}
            </p>
          )}
          <Button type="button" size="decision" disabled={!destination || action.isPending}
            onClick={() => action.mutate(() => apiClient.post(path + "/runs/" + run + "/consent", {
              destination, engine, timezone: rule.timezone,
            }))}>
            {isPrompt ? ui("오늘 외부 전송 허용") : ui("오늘 외부 요약 허용")}
          </Button>
        </>
      )}
      <Notice error={destinations.error || action.error} />
    </section>
  );
}

function RuleCard({
  roomId,
  roomRules,
  rule: r,
  path,
  refresh,
  onUseSource,
  onOpenDocument,
  target,
}: {
  roomId: string;
  roomRules: Rule[];
  rule: Rule;
  path: string;
  refresh: () => Promise<unknown>;
  onUseSource: UseSource;
  onOpenDocument: OpenDocument;
  target?: AttentionItem;
}) {
  const ui = useWorkspaceText();
  const [editing, setEditing] = useState(false);
  const [history, setHistory] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const action = useWorkbenchAction(refresh);
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    if (target) heading.current?.focus();
  }, [target]);
  const post = (name: string, run?: string | null) =>
    action.mutate(() => apiClient.post(path + "/" + name + (run ? "?expected_run=" + encodeURIComponent(run) : "")));
  const busy = action.isPending;
  const captcha = r.last_status === "WAITING_CAPTCHA";
  const waiting = captcha || r.last_status === "WAITING_AUTH";
  const selectedLogin = target?.kind === "login" || target?.kind === "captcha" ? target.run_id : undefined;
  const stale = selectedLogin && (!waiting || r.active_id !== selectedLogin);
  return (
    <section className={sectionClass} aria-busy={busy}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <h3 ref={heading} tabIndex={target ? -1 : undefined} className="text-body min-w-0 font-semibold wrap-anywhere">{r.name}</h3>
        <WorkbenchStatus live>{r.enabled ? ui("예약 켜짐") : ui("예약 꺼짐")}</WorkbenchStatus>
      </div>
      <p className={hintClass}>
        {r.at_time
          ? (r.weekday == null
              ? ui("매일")
              : ("" + ui("매주") + " ") + [ui("월"), ui("화"), ui("수"), ui("목"), ui("금"), ui("토"), ui("일")][r.weekday] + ui("요일")) +
            " " +
            r.at_time
          : r.interval_minutes + ui("분마다")}{" "}
        · {r.timezone}
      </p>
      <p className="text-body">
        <span className="font-medium">{ui("다음 실행")}</span>{" "}
        {r.enabled && r.next_due ? (
          <time dateTime={r.next_due}>{formatRunTime(r.next_due, r.timezone, ui.locale)}</time>
        ) : (
          ui("예정 없음")
        )}
      </p>
      {target && (
        <p className={hintClass}>{ui("선택한 시각 ·")} <time dateTime={target.occurred_at}>{formatRunTime(target.occurred_at, r.timezone, ui.locale)}</time>
        </p>
      )}
      {safeLink(r.url) && (
        <a
          className="text-body text-link block wrap-anywhere underline underline-offset-2"
          href={safeLink(r.url)}
          target="_blank"
          rel="noreferrer"
        >
          {r.url}
        </a>
      )}
      {r.task?.kind === "prompt" && r.prompt_engine && (
        <p className={hintClass}>
          {ui("AI 프롬프트 실행")} · {ui(promptEngineLabels[r.prompt_engine].label)}
          {r.prompt_model ? ` · ${r.prompt_model}` : ""}
          {(r.task.source_file_ids?.length ?? 0) + (r.task.monitor_rule_ids?.length ?? 0) > 0
            ? ` · ${ui("첨부 자료")} ${(r.task.source_file_ids?.length ?? 0) + (r.task.monitor_rule_ids?.length ?? 0)}`
            : ""}
        </p>
      )}
      {r.last_status && (
        <div className="text-body flex flex-wrap items-center gap-2">
          <span className="font-medium">{ui("최근 회차")}</span>
          <MonitorRunStatus code={r.last_status} live />
        </div>
      )}
      {r.last_status && monitorStatusGuidance(r.last_status, r.task?.kind) && (
        <p className={hintClass}>{ui(monitorStatusGuidance(r.last_status, r.task?.kind) ?? "")}</p>
      )}
      {target?.kind === "consent" && r.last_status === "EXTERNAL_CONSENT_REQUIRED" && !r.active_id && (
        <BlockedConsent rule={r} run={target.run_id} path={path} refresh={refresh} />
      )}
      {target?.kind === "consent" && (r.last_status !== "EXTERNAL_CONSENT_REQUIRED" || r.active_id) && (
        <p role="status" className={hintClass}>{ui("선택한 회차에서는 더 이상 전송 동의를 받을 수 없습니다.")}</p>
      )}
      {stale && <p role="status" className={hintClass}>{ui("선택한 인증 대기가 끝났습니다. 현재 예약 상태를 확인하세요.")}</p>}
      {waiting && !stale && (!target || selectedLogin) && (
        <div className="text-body bg-status-warning/10 rounded-card space-y-2 p-3">
          <p>{ui(captcha ? "{0} 작업 탭에서 CAPTCHA를 직접 풀고 원래 업무 페이지로 돌아오세요." : "{0} 작업 탭에서 로그인하고 원래 업무 페이지로 돌아온 뒤 재개하세요.", [r.browser === "chrome" ? "Chrome" : "ego lite"])}</p>
          <Button size="decision" disabled={busy || !r.active_id} onClick={() => post("resume", selectedLogin ?? r.active_id)}>{ui(captcha ? "인증 완료 · 재개" : "로그인 완료 · 재개")}
          </Button>
        </div>
      )}
      {!target && r.missed_count > 0 && (
        <div className="text-body bg-status-warning/10 rounded-card space-y-2 p-3">
          <p>{ui(r.task?.notice_scope ? "놓친 {0}회 중 가장 이른 기준일을 먼저 처리합니다." : "놓친 예약 {0}회를 한 번으로 묶었습니다.", [r.missed_count])}</p>
          <div className="flex flex-wrap items-center gap-2">
            <Button size="decision" disabled={busy} onClick={() => post("confirm")}>{ui("확인 후 실행")}
            </Button>
            <Button variant="outline" size="decision" disabled={busy} onClick={() => post("skip")}>{ui("건너뛰기")}
            </Button>
          </div>
        </div>
      )}
      <div className="flex flex-wrap gap-2">
        {(selectedLogin && !stale) || (!target && (
          waiting ||
          r.last_status === "SUMMARIZING" ||
          r.last_status === "RUNNING_PROMPT" ||
          r.last_status === "RUNNING" ||
          r.last_status === "QUEUED"
        )) ? (
          <Button
            variant="outline"
            size="sm"
            disabled={busy || !!stale || !r.active_id}
            onClick={() => post("cancel", selectedLogin ?? r.active_id)}
          >{ui("실행 취소")}
          </Button>
        ) : !target && (
          <Button
            variant="outline"
            size="sm"
            disabled={busy || r.missed_count > 0}
            onClick={() => post("run")}
          >{ui("지금 확인")}
          </Button>
        )}
        {!target && <Button
          variant="outline"
          size="sm"
          disabled={busy}
          onClick={() => action.mutate(() => apiClient.patch(path, { enabled: !r.enabled }))}
        >
          {r.enabled ? ui("예약 끄기") : ui("예약 켜기")}
        </Button>}
        {!target && <Button
          variant="ghost"
          size="sm"
          aria-expanded={editing}
          onClick={() => setEditing(!editing)}
        >
          {r.task && !["web", "prompt"].includes(r.task.kind) ? ui("관리") : ui("수정")}
        </Button>}
        <Button
          variant="ghost"
          size="sm"
          aria-expanded={history}
          onClick={() => setHistory(!history)}
        >{ui("실행 기록")}
        </Button>
      </div>
      {!target && editing && (
        <>
          {(!r.task || r.task.kind === "web") && (
            <MonitorForm
              rule={r}
              path={path}
              saved={async () => {
                await refresh();
                setEditing(false);
              }}
            />
          )}
          {r.task?.kind === "prompt" && (
            <PromptRuleEditForm
              roomId={roomId}
              rule={r}
              path={path}
              saved={async () => {
                await refresh();
                setEditing(false);
              }}
            />
          )}
          {r.task?.kind === "checklist" ? (
            <ul aria-label={ui("게시할 체크리스트")} className="text-body list-disc space-y-1 pl-5">
              {r.task.items?.map((item, index) => <li key={index} className="wrap-anywhere">{item}</li>)}
            </ul>
          ) : (
            r.task && !["web", "prompt"].includes(r.task.kind) && <p className={hintClass}>{r.task.instruction}</p>
          )}
          <Button size="sm" variant="ghost" onClick={() => { action.reset(); setDeleting(true); }}>{ui("예약 삭제")}
          </Button>
          <ConfirmDialog
            open={deleting}
            onOpenChange={(open) => { if (!busy) setDeleting(open); }}
            title={ui("예약을 삭제할까요?")}
            description={ui("‘{0}’ 예약을 삭제하면 이후 회차가 실행되지 않습니다.", [r.name])}
            cancelLabel={ui("취소")}
            confirmLabel={ui("삭제 확인")}
            destructive
            loading={busy}
            onConfirm={() => action.mutate(() => apiClient.delete(path), { onSuccess: () => setDeleting(false) })}
          >
            {deleting && <Notice error={action.error} />}
          </ConfirmDialog>
        </>
      )}
      {r.task?.kind==="modify" && (editing || history || target?.kind==="notice") && <NoticeManagement room={roomId} roomRules={roomRules} key={r.id+JSON.stringify(r.task.notice_scope?.source_ids)} path={path} scope={r.task.notice_scope} fixed={r.task.change} fixedSource={r.task.source_id} timezone={r.timezone} refresh={refresh}/>}
      {(history || target?.kind==="notice") && (
        <RunHistory
          path={path.slice("/workbench/".length)}
          timezone={r.timezone} rule={r} refreshRule={refresh} targetId={target?.kind==="notice"?target.run_id:undefined}
          onUseSource={onUseSource}
          onOpenDocument={onOpenDocument}
        />
      )}
      <Notice error={action.error} />
    </section>
  );
}

export function MonitorPanel({
  roomId,
  onUseSource,
  onOpenDocument,
  target: attentionTarget,
}: {
  roomId: string;
  onUseSource: UseSource;
  onOpenDocument: OpenDocument;
  target?: AttentionItem;
}) {
  const ui = useWorkspaceText();
  const path = roomPath(roomId) + "/monitors";
  const query = useWorkbenchData<Rule[]>(path, 3000);
  const [adding, setAdding] = useState(false);
  const [creatingTask, setCreatingTask] = useState(false);
  const [showList, setShowList] = useState(false);
  const target = showList ? undefined : attentionTarget;
  const visibleRules = target ? query.data?.filter((rule) => rule.id === target.rule_id) : query.data;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-body font-semibold">{target ? ui("선택한 회차") : ui("이 방의 예약")}</h3>
        {target ? (
          <Button size="sm" variant="outline" onClick={() => setShowList(true)}>{ui("예약 목록으로")}</Button>
        ) : (
        <div className="flex flex-wrap gap-2">
          <Button
            size="sm"
            variant="outline"
            aria-expanded={creatingTask}
            onClick={() => {
              setAdding(false);
              setCreatingTask(!creatingTask);
            }}
          >
            {creatingTask ? ui("입력 닫기") : ui("새 예약 제안")}
          </Button>
          <Button
            size="sm"
            variant="outline"
            aria-expanded={adding}
            onClick={() => {
              setCreatingTask(false);
              setAdding(!adding);
            }}
          >
            {adding ? ui("입력 닫기") : ui("페이지 등록")}
          </Button>
        </div>
        )}
      </div>
      {creatingTask && (
        <ScheduleDraft
          room={roomId}
          onCancel={() => setCreatingTask(false)}
          onDone={() => {
            setCreatingTask(false);
            void query.refetch();
          }}
        />
      )}
      {adding && (
        <section className={sectionClass}>
          <h3 className="text-body font-semibold">{ui("새 예약")}</h3>
          <MonitorForm
            path={"/workbench/" + path}
            saved={async () => {
              await query.refetch();
              setAdding(false);
            }}
          />
        </section>
      )}
      <Notice error={query.error} />
      {query.isPending && <p className={hintClass}>{ui("예약 조회 중…")}</p>}
      {!target && query.data?.length === 0 && (
        <p className={hintClass}>{ui("등록한 예약이 없습니다. 앱이 실행 중이고 기기가 깨어 있을 때 처리합니다.")}
        </p>
      )}
      {target && query.data && !query.data.some((rule) => rule.id === target.rule_id) && (
        <p role="status" className={hintClass}>{ui("이 예약을 더 이상 열 수 없습니다.")}</p>
      )}
      {visibleRules?.map((r) => (
        <RuleCard
          roomId={roomId}
          roomRules={query.data ?? []}
          key={r.id}
          rule={r}
          path={"/workbench/" + path + "/" + r.id}
          refresh={query.refetch}
          onUseSource={onUseSource}
          onOpenDocument={onOpenDocument}
          target={target?.rule_id === r.id ? target : undefined}
        />
      ))}
    </div>
  );
}
