"use client";

import { useEffect, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import {
  Table,
  TableBody,
  TableCaption,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { statuses, type EvalCase, type EvalResult, type EvalSnapshot } from "./contracts";

const endpoint = "/api/dev/eval";
const labels = {
  pass: "일치",
  fail: "불일치",
  skipped: "건너뜀",
  pytest: "pytest",
  deferred: "보류",
  error: "오류",
  pending: "미실행",
};
const dispositions = { runner: "콘솔 실행", pytest: "pytest", deferred: "보류" };
const tones = {
  pass: "bg-status-success/10 text-status-success",
  fail: "bg-status-danger/10 text-status-danger",
  error: "bg-status-danger/10 text-status-danger",
  skipped: "bg-status-warning/10 text-status-warning",
  pytest: "bg-muted text-foreground",
  deferred: "bg-muted text-muted-foreground",
  pending: "bg-muted text-muted-foreground",
};
const startup = [
  "cd backend",
  "python -m evals.serve --work-dir /tmp/pooka-eval",
  "",
  "cd frontend",
  "POOKA_EVAL_WORK_DIR=/tmp/pooka-eval npm run dev",
].join("\n");
const select =
  "min-h-control w-full rounded-md border border-input bg-card px-2 text-body focus-visible:outline-2 focus-visible:outline-ring";
const section = "min-w-0 space-y-3 rounded-card border bg-card p-3";

function defaultStatus(item: EvalCase, result?: EvalResult) {
  return result?.status ?? (item.disposition === "runner" ? "pending" : item.disposition);
}

function ResultBadge({ item, result }: { item: EvalCase; result?: EvalResult }) {
  const status = defaultStatus(item, result);
  return (
    <Badge variant="outline" className={"text-meta border-0 " + tones[status]}>
      {labels[status]}
    </Badge>
  );
}

function Filter({
  label,
  value,
  onChange,
  options,
}: {
  label: string;
  value: string;
  onChange: (next: string) => void;
  options: { id: string; text: string }[];
}) {
  return (
    <label className="text-body grid gap-1">
      {label}
      <select
        aria-label={label}
        value={value}
        onChange={(event) => onChange(event.target.value)}
        className={select}
      >
        <option value="">전체</option>
        {options.map(({ id, text }) => (
          <option key={id} value={id}>
            {text}
          </option>
        ))}
      </select>
    </label>
  );
}

function options(values: string[]) {
  return [...new Set(values)].sort().map((value) => ({ id: value, text: value }));
}

function startError(status: number) {
  if (status === 401) return "평가 서버 토큰을 확인할 수 없습니다. 개발 서버를 다시 시작하세요.";
  if (status === 501) return "이 사례는 터미널의 pytest에서 실행합니다.";
  return "평가를 완료하지 못했습니다. 평가 서버 연결을 확인하세요.";
}

export function EvalConsole() {
  const [data, setData] = useState<EvalSnapshot>();
  const [results, setResults] = useState<Record<string, EvalResult>>({});
  const [suite, setSuite] = useState("");
  const [disposition, setDisposition] = useState("");
  const [status, setStatus] = useState("");
  const [stage, setStage] = useState("");
  const [active, setActive] = useState("");
  const [busy, setBusy] = useState("");
  const running = useRef(false);
  const details = useRef<HTMLHeadingElement>(null);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const items = data?.cases ?? [];
  const visible = items.filter(
    (item) =>
      (!suite || suite === item.suite) &&
      (!disposition || disposition === item.disposition) &&
      (!status || status === defaultStatus(item, results[item.id])) &&
      (!stage || stage === item.route),
  );
  const selected = items.find((item) => item.id === active);
  const selectedResult = results[active];
  const runnable = (rows: EvalCase[]) => rows.filter((item) => item.disposition === "runner");
  const ready = data?.availability === "ready" && !busy;
  const totalWith = (names: (typeof statuses)[number][]) =>
    items.filter((item) => names.some((name) => name === defaultStatus(item, results[item.id])))
      .length;

  async function load(signal?: AbortSignal) {
    setError("");
    try {
      const response = await fetch(endpoint, { signal, cache: "no-store" });
      if (!response.ok) throw new Error();
      const next = (await response.json()) as EvalSnapshot;
      setData(next);
      setResults(next.results);
    } catch {
      if (!signal?.aborted) setError("평가 콘솔에 연결하지 못했습니다.");
    }
  }

  useEffect(() => {
    const controller = new AbortController();
    void load(controller.signal);
    return () => controller.abort();
  }, []);

  function focusDetail() {
    requestAnimationFrame(() => details.current?.focus({ preventScroll: false }));
  }

  async function run(rows: EvalCase[], openDetails = false) {
    const pending = runnable(rows);
    if (!pending.length || data?.availability !== "ready" || running.current) return;
    running.current = true;
    setError("");
    let done = 0;
    setBusy(pending[0]!.id);
    try {
      for (const item of pending) {
        setBusy(item.id);
        const response = await fetch(`${endpoint}/${encodeURIComponent(item.id)}`, {
          method: "POST",
        });
        done++;
        if (response.ok) {
          const result = (await response.json()) as EvalResult;
          setResults((previous) => ({ ...previous, [item.id]: result }));
        } else {
          setResults((previous) => ({ ...previous, [item.id]: { status: "error" } }));
          setError(startError(response.status));
          if ([401, 403, 503].includes(response.status)) break;
        }
        setMessage(`${done} / ${pending.length}건 확인`);
      }
    } catch {
      setError("평가 서버 연결이 끊겼습니다. 마지막 결과를 보존했습니다.");
    } finally {
      setBusy("");
      running.current = false;
      if (openDetails) {
        setActive(pending[0]!.id);
        focusDetail();
      }
    }
  }

  const reproduce =
    selected?.disposition === "pytest" && selected.detail
      ? `cd backend && python -m pytest ${selected.detail}`
      : selected
        ? `cd backend && python -m evals.report --case ${selected.id}`
        : "";

  async function copyCommand() {
    try {
      await navigator.clipboard.writeText(reproduce);
      setMessage("재현 명령을 복사했습니다.");
    } catch {
      setMessage("복사하지 못했습니다. 상세의 명령을 선택해 복사하세요.");
    }
  }

  function saveReport() {
    const rows = items.flatMap((item) => {
      const status = defaultStatus(item, results[item.id]);
      if (status === "pending") return [];
      const result = results[item.id];
      return [
        {
          case_id: item.id,
          stage: item.stage,
          route: item.route,
          disposition: item.disposition,
          status,
          outcome: result?.outcome,
          reason_code: result?.reason,
          mismatch: result?.mismatch,
          observed_effects: result?.effects,
          elapsed_ms: result?.elapsed,
          output_fields: result?.fields,
        },
      ];
    });
    const summary: Record<string, number> = {};
    for (const row of rows) summary[row.status] = (summary[row.status] ?? 0) + 1;
    const elapsed_ms = rows.reduce((total, row) => total + (row.elapsed_ms ?? 0), 0);
    const report = { schema_version: 1, cases: rows.length, summary, elapsed_ms, rows };
    const blob = new Blob([JSON.stringify(report, null, 2) + "\n"], {
      type: "application/json",
    });
    const href = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = href;
    link.download = "pooka-eval-report.json";
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(href), 1_000);
  }

  return (
    <main lang="ko" className="mx-auto w-full max-w-screen-2xl space-y-4 p-4 sm:p-6">
      <header className="flex flex-wrap items-start justify-between gap-3 border-b pb-4">
        <div className="space-y-2">
          <h1 className="text-xl font-semibold tracking-tight">평가 콘솔</h1>
          <p role="status" className="text-meta text-muted-foreground">
            {!data
              ? "연결 확인 중"
              : data.availability === "ready"
                ? "평가 서버 연결됨"
                : data.availability === "token"
                  ? "평가 서버 토큰 확인 필요"
                  : "평가 서버 연결 안 됨"}
            {data?.report === "loaded" && " · 마지막 보고서 불러옴"}
          </p>
          <dl className="text-body flex flex-wrap gap-x-4 gap-y-1">
            <div className="flex gap-1">
              <dt>전체</dt>
              <dd>{items.length}</dd>
            </div>
            <div className="flex gap-1">
              <dt>일치</dt>
              <dd>{totalWith(["pass"])}</dd>
            </div>
            <div className="flex gap-1">
              <dt>pytest</dt>
              <dd>{totalWith(["pytest"])}</dd>
            </div>
            <div className="flex gap-1">
              <dt>불일치</dt>
              <dd>{totalWith(["fail"])}</dd>
            </div>
          </dl>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button
            size="decision"
            disabled={!ready || !runnable(visible).length}
            onClick={() => void run(visible)}
          >
            거른 사례 실행
          </Button>
          <Button
            size="decision"
            variant="outline"
            disabled={!ready || !runnable(items).length}
            onClick={() => void run(items)}
          >
            전체 보고서 실행
          </Button>
          <Button
            size="decision"
            variant="outline"
            disabled={!!busy || !Object.keys(results).length}
            onClick={saveReport}
          >
            보고서 JSON 저장
          </Button>
        </div>
      </header>
      {((data && data.availability !== "ready") || error || data?.report === "invalid") && (
        <section className={section} aria-label="평가 서버 알림">
          {error && (
            <p role="alert" className="text-body text-status-danger">
              {error}
            </p>
          )}
          {data?.report === "invalid" && (
            <p role="status" className="text-body">
              마지막 보고서를 읽을 수 없습니다.
            </p>
          )}
          {data && data.availability !== "ready" && (
            <>
              <p className="text-body">
                {data.availability === "token"
                  ? "평가 서버 토큰이 바뀌었습니다. 개발 서버를 다시 시작하세요."
                  : "아래 명령을 저장소 루트에서 각각 새 터미널로 실행하세요."}
              </p>
              <pre className="bg-muted text-meta overflow-auto rounded-md p-2">{startup}</pre>
              <Button size="sm" variant="outline" onClick={() => void load()}>
                연결 다시 확인
              </Button>
            </>
          )}
        </section>
      )}
      <p className="text-meta text-muted-foreground" role="status" aria-live="polite">
        {busy ? `${busy} 실행 중` : message}
      </p>
      <div className="grid items-start gap-4 lg:grid-cols-[10rem_minmax(0,1fr)_17rem]">
        <aside className={section} aria-labelledby="eval-filters">
          <h2 id="eval-filters" className="text-body font-medium">
            사례 거르기
          </h2>
          <Filter
            label="자료군"
            value={suite}
            onChange={setSuite}
            options={options(items.map((item) => item.suite))}
          />
          <Filter
            label="처리 방식"
            value={disposition}
            onChange={setDisposition}
            options={Object.entries(dispositions).map(([id, text]) => ({ id, text }))}
          />
          <Filter
            label="결과"
            value={status}
            onChange={setStatus}
            options={Object.entries(labels).map(([id, text]) => ({ id, text }))}
          />
          <Filter
            label="단계 경로"
            value={stage}
            onChange={setStage}
            options={options(items.map((item) => item.route))}
          />
        </aside>
        <section
          className="rounded-card bg-card min-w-0 overflow-hidden border"
          aria-label="사례 결과"
        >
          <Table>
            <TableCaption className="sr-only">
              조건에 맞는 평가 사례 {visible.length}건
            </TableCaption>
            <TableHeader>
              <TableRow>
                <TableHead scope="col" className="h-8">
                  사례 ID
                </TableHead>
                <TableHead scope="col" className="h-8">
                  경로
                </TableHead>
                <TableHead scope="col" className="h-8">
                  결과
                </TableHead>
                <TableHead scope="col" className="h-8">
                  소요 시간
                </TableHead>
                <TableHead scope="col" className="h-8">
                  조작
                </TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {visible.map((item) => (
                <TableRow key={item.id} data-state={item.id === active ? "selected" : undefined}>
                  <TableCell>
                    <Button
                      type="button"
                      variant="ghost"
                      size="compact"
                      aria-pressed={item.id === active}
                      className="p-1 font-mono"
                      onClick={() => {
                        setActive(item.id);
                        focusDetail();
                      }}
                    >
                      {item.id}
                    </Button>
                  </TableCell>
                  <TableCell className="text-meta font-mono">{item.route}</TableCell>
                  <TableCell>
                    <ResultBadge item={item} result={results[item.id]} />
                  </TableCell>
                  <TableCell className="text-meta whitespace-nowrap">
                    {results[item.id]?.elapsed === undefined
                      ? "—"
                      : `${results[item.id]?.elapsed} ms`}
                  </TableCell>
                  <TableCell>
                    <Button
                      size="compact"
                      variant="outline"
                      aria-label={`${item.id} 실행`}
                      disabled={!ready || item.disposition !== "runner"}
                      onClick={() => void run([item], true)}
                    >
                      실행
                    </Button>
                  </TableCell>
                </TableRow>
              ))}
              {!visible.length && (
                <TableRow>
                  <TableCell colSpan={5} className="text-body p-4">
                    조건에 맞는 사례가 없습니다.
                  </TableCell>
                </TableRow>
              )}
            </TableBody>
          </Table>
        </section>
        <section className={section} aria-labelledby="eval-details">
          <h2
            id="eval-details"
            ref={details}
            tabIndex={-1}
            className="text-body focus-visible:outline-ring font-medium focus-visible:outline-2"
          >
            사례 상세
          </h2>
          {selected ? (
            <>
              <p className="text-body font-mono wrap-anywhere">{selected.id}</p>
              <ResultBadge item={selected} result={selectedResult} />
              <dl className="text-meta space-y-2">
                <div>
                  <dt className="text-muted-foreground">단계</dt>
                  <dd>{selected.stage}</dd>
                </div>
                <div>
                  <dt className="text-muted-foreground">TDD ID</dt>
                  <dd className="wrap-anywhere">{selected.tdd.join(", ") || "—"}</dd>
                </div>
                {selectedResult?.outcome && (
                  <div>
                    <dt className="text-muted-foreground">실행 결과 코드</dt>
                    <dd>{selectedResult.outcome}</dd>
                  </div>
                )}
                {(selectedResult?.reason ||
                  (selected.disposition === "deferred" && selected.detail)) && (
                  <div>
                    <dt className="text-muted-foreground">사유</dt>
                    <dd className="wrap-anywhere">{selectedResult?.reason ?? selected.detail}</dd>
                  </div>
                )}
                {selectedResult?.mismatch && (
                  <div>
                    <dt className="text-muted-foreground">첫 불일치 경로</dt>
                    <dd className="font-mono wrap-anywhere">{selectedResult.mismatch}</dd>
                  </div>
                )}
                {!!selected.effects.length && (
                  <div>
                    <dt className="text-muted-foreground">관측 효과</dt>
                    <dd>
                      <ul>
                        {selected.effects.map((key) => (
                          <li key={key} className="font-mono wrap-anywhere">
                            {key} · {selectedResult?.effects?.[key] ?? "—"}
                          </li>
                        ))}
                      </ul>
                    </dd>
                  </div>
                )}
                {!!selectedResult?.fields?.length && (
                  <div>
                    <dt className="text-muted-foreground">출력 필드</dt>
                    <dd className="font-mono wrap-anywhere">{selectedResult.fields.join(", ")}</dd>
                  </div>
                )}
              </dl>
              <pre className="bg-muted text-meta rounded-md p-2 wrap-anywhere whitespace-pre-wrap">
                {reproduce}
              </pre>
              <div className="flex flex-wrap gap-2">
                <Button size="sm" variant="outline" onClick={() => void copyCommand()}>
                  재현 명령 복사
                </Button>
                <Button
                  size="sm"
                  variant="outline"
                  disabled={!ready || selected.disposition !== "runner"}
                  onClick={() => void run([selected], true)}
                >
                  다시 실행
                </Button>
              </div>
              {selected.disposition !== "pytest" && (
                <details className="text-meta">
                  <summary className="cursor-pointer">합성 입력과 정답을 보는 명령</summary>
                  <p className="font-mono wrap-anywhere">
                    cd backend &amp;&amp; python -m evals.corpus_io --show {selected.id}
                  </p>
                </details>
              )}
            </>
          ) : (
            <p className="text-meta text-muted-foreground">
              사례를 선택하면 검증 결과와 재현 명령을 볼 수 있습니다.
            </p>
          )}
        </section>
      </div>
    </main>
  );
}
