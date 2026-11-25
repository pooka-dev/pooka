"use client";

import { SavedPages } from "./saved-pages";
import { PublicSearch } from "./public-search";
import { useId, useState } from "react";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { Input } from "@/components/ui/input";
import { apiClient } from "@/lib/api-client";
import {
  Notice,
  orderedRuntimes,
  fieldClass,
  hintClass,
  roomPath,
  safeLink,
  sectionClass,
  useWorkbenchAction,
  useWorkbenchData,
} from "./shared";

interface RuleForm {
  name: string;
  url: string;
  selector: string;
  at_time?: string | null;
  weekday?: number | null;
  summary_engine?: string;
  allow_external?: boolean;
  response_scope?: { path: string; field: string } | null;
  interval_minutes: number;
  timezone: string;
}
interface Rule extends RuleForm {
  id: string;
  enabled: boolean;
  next_due: string | null;
  last_status: string | null;
  missed_count: number;
}
interface History {
  id: string;
  status: string;
  created_at: string;
  summary: string;
  source_url: string;
  source_file_id?: string | null;
}
type UseSource = (id: string, name: string) => void;

const statuses: Record<string, string> = {
  OCR_MISSING: "로컬 OCR 설치 필요",
  OCR_UNCERTAIN: "이미지 판독 결과 확인 필요",
  SUMMARY_FAILED: "변경분 요약 실패",
  SUMMARIZING: "변경분 요약 중",
  BASELINE_SAVED: "기준 페이지 저장",
  CHANGED: "변경 감지",
  BROWSER_MISSING: "ego-lite 설치 필요",
  BROWSER_ERROR: "브라우저 연결 오류",
  INCOMPLETE: "읽기 범위 확인 필요",
  STORAGE_FULL: "저장 한도 도달",
  EXPIRED: "확인 시간 만료",
  QUEUED: "실행 대기",
  PROTECTION_BLOCKED: "개인정보 검사로 중단",
  WAITING_AUTH: "로그인 대기",
  READY: "예약 대기",
  COLLECTED: "수집 완료",
  SKIPPED_MISSED: "놓친 예약 건너뜀",
  RUNNING: "페이지 확인 중",
  DRAFT_READY: "초안 준비",
  SKIPPED_NO_CHANGE: "변경 없음",
  FAILED: "실패",
  CANCELED: "취소",
  CANCELLED: "취소",
  PAUSED: "일시 정지",
};

function MonitorForm({
  rule,
  path,
  saved,
}: {
  rule?: Rule;
  path: string;
  saved: () => Promise<unknown>;
}) {
  const formId = useId();
  const doctor = useWorkbenchData<import("./shared").Doctor>("runtime/doctor");

  const [form, setForm] = useState<RuleForm>(() => ({
    name: rule?.name ?? "",
    url: rule?.url ?? "",
    selector: rule?.selector ?? "main",
    at_time: rule?.at_time ?? null,
    weekday: rule?.weekday ?? null,
    summary_engine: rule?.summary_engine ?? "diff",
    allow_external: rule?.allow_external ?? false,
    response_scope: rule?.response_scope ?? null,
    interval_minutes: rule?.interval_minutes ?? 60,
    timezone: rule?.timezone ?? (Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC"),
  }));
  const summaryEngines = orderedRuntimes(doctor.data, "web").filter(
    (r) => r.protected && (r.available || r.id === form.summary_engine),
  );
  const recommended = summaryEngines.find((r) => r.available);
  const action = useWorkbenchAction(saved);
  const [yaml, setYaml] = useState("");
  const preview = useWorkbenchAction(() => {});

  return (
    <form
      className="mt-3 space-y-3"
      onSubmit={(e) => {
        e.preventDefault();
        action.mutate(() => (rule ? apiClient.patch(path, form) : apiClient.post(path, form)));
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
          <summary className="cursor-pointer text-sm">YAML 설정 가져오기</summary>
          <Textarea
            aria-label="예약 YAML"
            className="mt-2 font-mono text-xs"
            value={yaml}
            onChange={(e) => setYaml(e.target.value)}
            placeholder={
              "Task:\n  name: 포털 공지\n  url: https://example.org/notices\n  selector: main\n  skill: ego-browser\nSkill:\n  name: ego-browser\nTrigger:\n  task: 포털 공지\n  interval_minutes: 60\n  timezone: Asia/Seoul"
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
          >
            설정 미리보기
          </Button>
          <Notice error={preview.error} />
        </details>
      )}
      <label className={fieldClass}>
        변경 요약 실행기
        <select
          className="rounded-md border p-2"
          value={form.summary_engine ?? "diff"}
          onChange={(e) =>
            setForm({ ...form, summary_engine: e.target.value, allow_external: false })
          }
        >
          <option value="diff">로컬 변경 비교</option>
          {summaryEngines.map((r) => (
            <option value={r.id} key={r.id}>
              {r.label}
              {r.id === recommended?.id ? " · 웹 우선순위 1순위" : ""}
            </option>
          ))}
        </select>
      </label>
      {["managed", "claude-managed", "company"].includes(form.summary_engine ?? "") && (
        <label className="flex gap-2 text-sm">
          <input
            required
            type="checkbox"
            checked={form.allow_external ?? false}
            onChange={(e) => setForm({ ...form, allow_external: e.target.checked })}
          />{" "}
          이 규칙에서 검사한 변경분을 선택한 외부 모델로 보냅니다.
        </label>
      )}
      <label htmlFor={formId + "-0"} className={fieldClass}>
        페이지 이름
        <Input
          id={formId + "-0"}
          required
          maxLength={100}
          value={form.name}
          onChange={(e) => setForm({ ...form, name: e.target.value })}
        />
      </label>
      <label htmlFor={formId + "-1"} className={fieldClass}>
        주소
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
        <summary className="cursor-pointer text-sm">같은 사이트의 JSON 응답 필드 읽기</summary>
        <label htmlFor={formId + "-response-path"} className={fieldClass}>
          응답 경로
          <Input
            id={formId + "-response-path"}
            placeholder="/api/notices"
            value={form.response_scope?.path ?? ""}
            onChange={(e) =>
              setForm({
                ...form,
                allow_external: false,
                response_scope: e.target.value
                  ? { path: e.target.value, field: form.response_scope?.field ?? "" }
                  : null,
              })
            }
          />
        </label>
        {form.response_scope && (
          <label htmlFor={formId + "-field-path"} className={fieldClass}>
            저장할 필드
            <Input
              id={formId + "-field-path"}
              required
              placeholder="notices[].title"
              value={form.response_scope.field}
              onChange={(e) =>
                setForm({
                  ...form,
                  allow_external: false,
                  response_scope: { path: form.response_scope!.path, field: e.target.value },
                })
              }
            />
          </label>
        )}
      </details>
      <label htmlFor={formId + "-2"} className={fieldClass}>
        읽을 범위 (CSS 선택자)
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
        <code>canvas#notice</code>로 지정하면 해당 캔버스만 로컬 OCR로 읽고 원본 이미지는
        폐기합니다.
      </p>
      <label className={fieldClass}>
        실행 방식
        <select
          className="rounded-md border p-2"
          value={form.at_time ? (form.weekday != null ? "weekly" : "daily") : "interval"}
          onChange={(e) =>
            setForm({
              ...form,
              at_time: e.target.value === "interval" ? null : form.at_time || "09:00",
              weekday: e.target.value === "weekly" ? 0 : null,
            })
          }
        >
          <option value="interval">분 간격</option>
          <option value="daily">매일</option>
          <option value="weekly">매주</option>
        </select>
      </label>
      {form.at_time && (
        <label className={fieldClass}>
          실행 시각
          <input
            type="time"
            required
            value={form.at_time}
            onChange={(e) => setForm({ ...form, at_time: e.target.value })}
          />
        </label>
      )}
      {form.weekday != null && (
        <label className={fieldClass}>
          요일
          <select
            value={form.weekday}
            onChange={(e) => setForm({ ...form, weekday: Number(e.target.value) })}
          >
            {["월", "화", "수", "목", "금", "토", "일"].map((day, index) => (
              <option value={index} key={day}>
                {day}요일
              </option>
            ))}
          </select>
        </label>
      )}
      <div className="grid grid-cols-2 gap-2">
        <label hidden={!!form.at_time} htmlFor={formId + "-3"} className={fieldClass}>
          주기 (분)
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
        <label htmlFor={formId + "-4"} className={fieldClass}>
          시간대
          <Input
            id={formId + "-4"}
            required
            placeholder="Asia/Seoul"
            value={form.timezone}
            onChange={(e) => setForm({ ...form, timezone: e.target.value })}
          />
        </label>
      </div>
      <Button size="sm" disabled={action.isPending} type="submit">
        {rule ? "변경 저장" : "예약 추가"}
      </Button>
      <Notice error={action.error} />
    </form>
  );
}

function RunHistory({ path, onUseSource }: { path: string; onUseSource: UseSource }) {
  const history = useWorkbenchData<History[]>(path + "/history", 5000);
  return (
    <div className="space-y-2 text-sm">
      <Notice error={history.error} />
      {history.isPending && <p>기록 조회 중…</p>}
      {history.data?.length === 0 && <p>실행 기록이 없습니다.</p>}
      <ol className="divide-y">
        {history.data?.map((h) => (
          <li key={h.id} className="space-y-1 py-2">
            <p>
              {statuses[h.status] ?? h.status} · {new Date(h.created_at).toLocaleString()}
            </p>
            <p className="break-words whitespace-pre-wrap">{h.summary}</p>
            {safeLink(h.source_url) && (
              <a
                className="mr-3 underline"
                target="_blank"
                rel="noreferrer"
                href={safeLink(h.source_url)}
              >
                출처 열기
              </a>
            )}
            {h.source_file_id && (
              <Button
                size="sm"
                variant="outline"
                onClick={() =>
                  onUseSource(
                    h.source_file_id!,
                    "웹 수집 · " + new Date(h.created_at).toLocaleString(),
                  )
                }
              >
                문서 근거로 사용
              </Button>
            )}
          </li>
        ))}
      </ol>
    </div>
  );
}

function RuleCard({
  rule: r,
  path,
  refresh,
  onUseSource,
}: {
  rule: Rule;
  path: string;
  refresh: () => Promise<unknown>;
  onUseSource: UseSource;
}) {
  const [editing, setEditing] = useState(false);
  const [history, setHistory] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const action = useWorkbenchAction(refresh);
  const post = (name: string) => action.mutate(() => apiClient.post(path + "/" + name));
  const busy = action.isPending;
  const waiting = r.last_status === "WAITING_AUTH";
  return (
    <section className={sectionClass}>
      <div className="flex justify-between gap-2">
        <h3 className="min-w-0 font-semibold break-words">{r.name}</h3>
        <span role="status" className="shrink-0 text-sm">
          {r.enabled ? "예약 켜짐" : "예약 꺼짐"}
        </span>
      </div>
      <p className={hintClass}>
        {r.at_time
          ? (r.weekday == null
              ? "매일"
              : "매주 " + ["월", "화", "수", "목", "금", "토", "일"][r.weekday] + "요일") +
            " " +
            r.at_time
          : r.interval_minutes + "분마다"}{" "}
        · {r.timezone}
        <br />
        {r.enabled &&
          r.next_due &&
          "다음 실행 " +
            new Date(r.next_due).toLocaleString(undefined, {
              timeZone: r.timezone,
              timeZoneName: "short",
            })}
      </p>
      {safeLink(r.url) && (
        <a
          className="block text-sm break-all underline"
          href={safeLink(r.url)}
          target="_blank"
          rel="noreferrer"
        >
          {r.url}
        </a>
      )}
      {r.last_status && (
        <p role="status" className="text-sm">
          {statuses[r.last_status] ?? r.last_status}
        </p>
      )}
      {waiting && (
        <div className="space-y-2 rounded border p-3 text-sm">
          <p>ego-lite의 작업 창에서 로그인한 뒤 같은 작업을 재개하세요.</p>
          <Button size="sm" disabled={busy} onClick={() => post("resume")}>
            로그인 완료 · 재개
          </Button>
        </div>
      )}
      {r.missed_count > 0 && (
        <div className="space-y-2 rounded border p-3 text-sm">
          <p>놓친 예약 {r.missed_count}회를 한 번으로 묶었습니다.</p>
          <div className="flex gap-2">
            <Button size="sm" disabled={busy} onClick={() => post("confirm")}>
              확인 후 실행
            </Button>
            <Button variant="outline" size="sm" disabled={busy} onClick={() => post("skip")}>
              건너뛰기
            </Button>
          </div>
        </div>
      )}
      <div className="flex flex-wrap gap-2">
        {waiting ||
        r.last_status === "SUMMARIZING" ||
        r.last_status === "RUNNING" ||
        r.last_status === "QUEUED" ? (
          <Button variant="outline" size="sm" disabled={busy} onClick={() => post("cancel")}>
            실행 취소
          </Button>
        ) : (
          <Button
            variant="outline"
            size="sm"
            disabled={busy || r.missed_count > 0}
            onClick={() => post("run")}
          >
            지금 확인
          </Button>
        )}
        <Button
          variant="outline"
          size="sm"
          disabled={busy}
          onClick={() => action.mutate(() => apiClient.patch(path, { enabled: !r.enabled }))}
        >
          {r.enabled ? "예약 끄기" : "예약 켜기"}
        </Button>
        <Button
          variant="ghost"
          size="sm"
          aria-expanded={editing}
          onClick={() => setEditing(!editing)}
        >
          수정
        </Button>
        <Button
          variant="ghost"
          size="sm"
          aria-expanded={history}
          onClick={() => setHistory(!history)}
        >
          실행 기록
        </Button>
      </div>
      {editing && (
        <>
          <MonitorForm
            rule={r}
            path={path}
            saved={async () => {
              await refresh();
              setEditing(false);
            }}
          />
          {deleting ? (
            <div className="flex items-center gap-2 text-sm">
              예약을 삭제할까요?
              <Button
                variant="destructive"
                size="sm"
                disabled={busy}
                onClick={() => action.mutate(() => apiClient.delete(path))}
              >
                삭제 확인
              </Button>
              <Button variant="ghost" size="sm" onClick={() => setDeleting(false)}>
                취소
              </Button>
            </div>
          ) : (
            <Button size="sm" variant="ghost" onClick={() => setDeleting(true)}>
              예약 삭제
            </Button>
          )}
        </>
      )}
      {history && <RunHistory path={path.slice("/workbench/".length)} onUseSource={onUseSource} />}
      <Notice error={action.error} />
    </section>
  );
}

export function MonitorPanel({ roomId, onUseSource }: { roomId: string; onUseSource: UseSource }) {
  const path = roomPath(roomId) + "/monitors";
  const query = useWorkbenchData<Rule[]>(path, 3000);
  const [adding, setAdding] = useState(false);
  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between">
        <h3 className="font-semibold">이 방의 웹 예약</h3>
        <Button
          size="sm"
          variant="outline"
          aria-expanded={adding}
          onClick={() => setAdding(!adding)}
        >
          {adding ? "입력 닫기" : "페이지 등록"}
        </Button>
      </div>
      {adding && (
        <section className={sectionClass}>
          <h3 className="font-semibold">새 예약</h3>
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
      {query.isPending && <p className={hintClass}>예약 조회 중…</p>}
      {query.data?.length === 0 && (
        <p className={hintClass}>
          등록한 페이지가 없습니다. 앱이 실행 중일 때 설정한 주기로 변경을 확인합니다.
        </p>
      )}
      {query.data?.map((r) => (
        <RuleCard
          key={r.id}
          rule={r}
          path={"/workbench/" + path + "/" + r.id}
          refresh={query.refetch}
          onUseSource={onUseSource}
        />
      ))}
    </div>
  );
}
