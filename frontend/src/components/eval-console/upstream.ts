import { createHash } from "node:crypto";
import { constants } from "node:fs";
import { open } from "node:fs/promises";
import { request as httpRequest } from "node:http";
import path from "node:path";
import { type NextRequest, NextResponse } from "next/server";
import {
  statuses,
  type EvalCase,
  type EvalResult,
  type EvalStatus,
  type EvalSnapshot,
} from "./contracts";

const prefix = "/api/v1/eval";
// These fixed routes are the boundary of the development proxy. A catalog cannot introduce
// an endpoint or nominate a command for the browser to run.
const stageRoutes = new Map(
  Object.entries({
    source: "/extract",
    extract: "/extract",
    resolve: "/resolve",
    privacy_prepare: "/prepare",
    consent: "/consent",
    dispatch: "/replay",
    response: "/validate",
    workbook: "/draft",
    proposal: "/validate",
    publication: "/publication/transition",
    privacy_score: "/score/privacy",
    workflow: "/workflow/replay",
    "cli/prepare": "/cli/prepare",
    cli: "/cli/replay",
    "web/capture": "/web/capture",
    "web/workflow": "/web/compare",
    "web/ocr": "/web/capture",
    "web/prepare": "/web/prepare",
    "web/validate": "/web/validate",
    "schedule/plan": "/schedule/plan",
    "schedule/finish": "/schedule/finish",
  }),
);
const pytestStages = new Map(
  Object.entries({
    privacy_prepare: "tests/test_corpus_privacy_runtime.py",
    privacy_score: "tests/test_corpus_scores.py",
    proposal: "tests/test_corpus_document_runtime.py",
    publication: "tests/test_corpus_document_runtime.py",
    cli: "tests/test_corpus_cli_runtime.py",
    "schedule/finish": "tests/test_corpus_monitoring_runtime.py",
  }),
);
const pytestCases = new Set(["web.child_ok", "web.child_exit_error", "web.child_two_results"]);
const stableReasons = new Set([
  "UNAUTHORIZED",
  "NOT_FOUND",
  "STAGE_MISMATCH",
  "RUN_CONSUMED",
  "VALIDATION_ERROR",
  "PYTEST_RUNNER",
  "DEFERRED",
  "CHROMIUM_UNAVAILABLE",
  "KORDOC_UNAVAILABLE",
  "NODE_UNAVAILABLE",
  "PILLOW_UNAVAILABLE",
  "PLAYWRIGHT_UNAVAILABLE",
]);

function pytestCommandSource(id: string, stage: string) {
  return pytestCases.has(id) ? "tests/test_corpus_monitoring_runtime.py" : pytestStages.get(stage);
}
const casePattern = /^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$/;
const identifier = /^[a-zA-Z][a-zA-Z0-9_/-]*$/;
const codePattern = /^[A-Z][A-Z0-9_]*$/;
const pathPattern = /^\$(?:(?:\.[a-zA-Z0-9_-]+)|(?:\[\d{1,5}\]))*$/;
const outcomes = new Set(["OK", "REVIEW_REQUIRED", "BLOCKED", "FAILED", "SKIPPED"]);
const maxBytes = 1_000_000;
const mismatchLabels = new Set([
  "expected an observed artifact",
  "invalid artifact location",
  "artifact mismatch",
  "field set mismatch",
  "length mismatch",
  "type mismatch",
  "value mismatch",
]);

class UpstreamError extends Error {
  constructor(readonly status: number) {
    super("평가 서버 요청 실패");
  }
}

export function reply(body: unknown, status = 200) {
  return NextResponse.json(body, {
    status,
    headers: { "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff" },
  });
}

export function localRequest(request: NextRequest, mutation = false) {
  const host = request.headers.get("host") ?? "";
  const origin = request.headers.get("origin");
  return (
    process.env.NODE_ENV === "development" &&
    /^(?:127\.0\.0\.1|localhost|\[::1\])(?::\d{1,5})?$/.test(host) &&
    (!mutation || origin === `http://${host}`) &&
    (!origin || origin === `http://${host}`) &&
    !request.nextUrl.search
  );
}

export async function emptyBody(request: NextRequest) {
  if (!request.body) return true;
  const reader = request.body.getReader();
  try {
    for (;;) {
      const { value, done } = await reader.read();
      if (done) return true;
      if (value.byteLength) {
        await reader.cancel();
        return false;
      }
    }
  } finally {
    reader.releaseLock();
  }
}

function object(input: unknown): Record<string, unknown> {
  if (!input || typeof input !== "object" || Array.isArray(input)) throw new UpstreamError(502);
  return input as Record<string, unknown>;
}

function label(value: unknown, regex: RegExp, secret?: string, limit = 96): string | undefined {
  return typeof value === "string" &&
    value.length <= limit &&
    regex.test(value) &&
    (!secret || !value.includes(secret))
    ? value
    : undefined;
}

function labels(value: unknown, regex: RegExp, secret?: string) {
  if (!Array.isArray(value) || value.length > 128) throw new UpstreamError(502);
  return value.flatMap((item) => {
    const name = label(item, regex, secret);
    return name ? [name] : [];
  });
}

function number(value: unknown) {
  return typeof value === "number" && Number.isFinite(value) && value >= 0 ? value : undefined;
}

async function readLocal(file: string, size: number, privateMode = false) {
  const handle = await open(file, constants.O_RDONLY | constants.O_NOFOLLOW | constants.O_NONBLOCK);
  try {
    const stats = await handle.stat();
    if (
      !stats.isFile() ||
      stats.size > size ||
      (privateMode &&
        process.platform !== "win32" &&
        ((stats.mode & 0o077) !== 0 || stats.uid !== process.getuid?.()))
    )
      throw new UpstreamError(503);
    const buffer = Buffer.alloc(size + 1);
    const read = await handle.read(buffer, 0, size + 1, 0);
    if (read.bytesRead > size || read.bytesRead !== stats.size) throw new UpstreamError(503);
    return buffer.subarray(0, read.bytesRead).toString("utf8");
  } finally {
    await handle.close();
  }
}

function workDir() {
  const dir = process.env.POOKA_EVAL_WORK_DIR;
  if (!dir || !path.isAbsolute(dir)) throw new UpstreamError(503);
  return dir;
}

async function connection() {
  const port = Number(process.env.POOKA_EVAL_PORT ?? "8766");
  if (!Number.isInteger(port) || port < 1 || port > 65535) throw new UpstreamError(503);
  const token = (await readLocal(path.join(workDir(), "eval.token"), 64, true)).trim();
  if (!/^[A-Za-z0-9_-]{43}$/.test(token)) throw new UpstreamError(503);
  return { token, port };
}

type Connection = Awaited<ReturnType<typeof connection>>;

function getJson(conn: Connection, route: string, method: "GET" | "POST" = "GET") {
  // A literal direct socket avoids proxy configuration and automatic redirects entirely.
  return new Promise<Record<string, unknown>>((resolve, reject) => {
    const request = httpRequest(
      {
        hostname: "127.0.0.1",
        port: conn.port,
        path: prefix + route,
        method,
        agent: false,
        headers: { Authorization: `Bearer ${conn.token}` },
      },
      (response) => {
        const status = response.statusCode ?? 502;
        if (status < 200 || status > 299) {
          response.destroy();
          reject(new UpstreamError(status >= 400 ? status : 502));
          return;
        }
        const data: Buffer[] = [];
        let size = 0;
        response.on("data", (chunk: Buffer) => {
          size += chunk.byteLength;
          if (size > maxBytes) {
            response.destroy();
            reject(new UpstreamError(502));
            return;
          }
          data.push(chunk);
        });
        response.once("error", () => reject(new UpstreamError(503)));
        response.once("aborted", () => reject(new UpstreamError(503)));
        response.once("end", () => {
          try {
            resolve(object(JSON.parse(Buffer.concat(data).toString("utf8"))));
          } catch {
            reject(new UpstreamError(502));
          }
        });
      },
    );
    const deadline = setTimeout(
      () => {
        request.destroy();
        reject(new UpstreamError(503));
      },
      method === "GET" ? 4_000 : 45_000,
    );
    request.once("close", () => clearTimeout(deadline));
    request.once("error", () => reject(new UpstreamError(503)));
    request.end();
  });
}

function safeCase(source: unknown, suite: string | undefined, secret?: string): EvalCase {
  const row = object(source);
  const id = label(row.case_id, casePattern, secret);
  const stage = label(row.stage, identifier, secret);
  const route = stage ? stageRoutes.get(stage) : undefined;
  if (!id || !stage || !route || row.route !== route) throw new UpstreamError(502);
  const disposition = row.disposition;
  if (disposition !== "pytest" && disposition !== "runner" && disposition !== "deferred") {
    throw new UpstreamError(502);
  }
  const group = id.split(".")[0]!;
  return {
    id,
    stage,
    route,
    disposition,
    suite: suite ?? (group === "doc" ? "documents" : group === "schedule" ? "web" : group),
    tdd: labels(row.tdd_ids, /^[A-Z][A-Z0-9]*-\d+$/, secret),
    effects: labels(row.effects, identifier, secret),
    detail:
      disposition === "pytest"
        ? pytestCommandSource(id, stage)
        : label(row.detail, codePattern, secret),
  };
}

async function catalog(conn: Connection) {
  const data = await getJson(conn, "/cases");
  if (data.schema_version !== 1 || !Array.isArray(data.items) || data.items.length > 256) {
    throw new UpstreamError(502);
  }
  return data.items.map((row) => safeCase(row, undefined, conn.token));
}

function safeResult(
  source: Record<string, unknown>,
  scenario: EvalCase,
  status: EvalStatus,
  secret?: string,
  shape?: Record<string, unknown>,
): EvalResult {
  const message = typeof source.mismatch === "string" ? source.mismatch : "";
  const split = message.indexOf(": ");
  const mismatch = label(message.slice(0, split), pathPattern, secret, 220);
  const effects =
    source.effects && typeof source.effects === "object"
      ? (source.effects as Record<string, unknown>)
      : {};
  return {
    status,
    elapsed: number(source.elapsed_ms),
    outcome:
      typeof source.outcome === "string" && outcomes.has(source.outcome)
        ? source.outcome
        : undefined,
    reason: label(source.reason_code, codePattern, secret),
    mismatch:
      mismatch &&
      mismatchLabels.has(message.slice(split + 2)) &&
      (!shape || knownPath(mismatch, shape))
        ? message
        : undefined,
    effects: Object.fromEntries(
      scenario.effects.flatMap((key) => {
        const raw = effects[key];
        const value = typeof raw === "boolean" ? Number(raw) : number(raw);
        return value === undefined || !Number.isInteger(value) || value > 1_000_000
          ? []
          : [[key, value]];
      }),
    ),
    fields: Array.isArray(source.field_names)
      ? labels(source.field_names, identifier, secret)
      : undefined,
  };
}

function knownPath(field: string, shape: Record<string, unknown>) {
  let node: unknown = shape;
  for (const match of field.matchAll(/\.([a-zA-Z0-9_-]+)|\[(\d{1,5})\]/g)) {
    const key = match[1] ?? Number(match[2]);
    if (!node || typeof node !== "object" || !Object.hasOwn(node, key)) return false;
    node = (node as Record<string | number, unknown>)[key];
  }
  return true;
}

type OracleShape = Record<string, unknown>;

function reportResults(
  source: Record<string, unknown>,
  scenarios: EvalCase[],
  secret?: string,
  shapes?: Map<string, OracleShape>,
) {
  if (
    source.schema_version !== 1 ||
    !Array.isArray(source.rows) ||
    source.rows.length < 1 ||
    source.rows.length > scenarios.length ||
    source.cases !== source.rows.length ||
    number(source.elapsed_ms) === undefined
  ) {
    throw new UpstreamError(502);
  }
  const index = new Map(scenarios.map((row) => [row.id, row]));
  const seen = new Set<string>();
  const counts = new Map<string, number>();
  const results = source.rows.map((candidate) => {
    const row = object(candidate);
    const scenario = typeof row.case_id === "string" ? index.get(row.case_id) : undefined;
    const status = statuses.find((name) => name === row.status);
    if (
      !scenario ||
      !status ||
      seen.has(scenario.id) ||
      row.stage !== scenario.stage ||
      row.disposition !== scenario.disposition ||
      (shapes && row.route !== scenario.route) ||
      (scenario.disposition === "runner"
        ? status === "pytest" || status === "deferred"
        : status !== scenario.disposition) ||
      (row.elapsed_ms !== undefined && number(row.elapsed_ms) === undefined)
    ) {
      throw new UpstreamError(502);
    }
    seen.add(scenario.id);
    counts.set(status, (counts.get(status) ?? 0) + 1);
    const shape = shapes?.get(scenario.id);
    const oracle = shape ? object(shape.output) : undefined;
    const allowedReason =
      !shapes ||
      row.reason_code === oracle?.reason_code ||
      (typeof row.reason_code === "string" && stableReasons.has(row.reason_code));
    const result = safeResult(
      {
        elapsed_ms: row.elapsed_ms,
        outcome: row.outcome,
        reason_code: allowedReason ? row.reason_code : undefined,
        mismatch: row.mismatch,
        effects: row.observed_effects,
      },
      scenario,
      status,
      secret,
      shape,
    );
    if (typeof row.mismatch === "string" && !result.mismatch) throw new UpstreamError(502);
    return [scenario.id, result] as const;
  });
  const summary = Object.entries(object(source.summary));
  if (summary.length !== counts.size || summary.some(([key, value]) => counts.get(key) !== value)) {
    throw new UpstreamError(502);
  }
  return Object.fromEntries(results);
}

const suites = ["documents", "core", "cli", "web"] as const;

async function localCatalog() {
  const root = path.resolve(process.cwd(), "../backend/evals/corpus/v1");
  const manifest = object(JSON.parse(await readLocal(path.join(root, "manifest.json"), maxBytes)));
  const inventory = object(manifest.sha256);
  if (manifest.schema_version !== 1) throw new UpstreamError(502);
  const groups = await Promise.all(
    suites.map(async (suite) => {
      const source = await readLocal(path.join(root, suite, "cases.json"), maxBytes);
      const hash = createHash("sha256").update(source).digest("hex");
      if (hash !== inventory[`evals/corpus/v1/${suite}/cases.json`]) throw new UpstreamError(502);
      const values: unknown = JSON.parse(source);
      if (!Array.isArray(values) || values.length > 256) throw new UpstreamError(502);
      return values.map((value) => ({ suite, item: object(value) }));
    }),
  );
  const shapes = new Map<string, OracleShape>();
  const cases = groups.flat().map(({ suite, item }) => {
    const stage = label(item.stage, identifier);
    const id = label(item.case_id, casePattern);
    if (!stage || !id || item.schema_version !== 1 || shapes.has(id)) throw new UpstreamError(502);
    const pytest = pytestCommandSource(id, stage);
    const scenario = safeCase(
      {
        case_id: id,
        stage,
        route: stageRoutes.get(stage),
        disposition: pytest ? "pytest" : "runner",
        detail: pytest,
        tdd_ids: item.tdd_ids,
        effects: Object.keys(object(item.effects)),
      },
      suite,
    );
    shapes.set(scenario.id, { case_id: id, output: item.expected, effects: item.effects });
    return scenario;
  });
  return { cases, shapes };
}

async function offline(availability: "offline" | "token"): Promise<EvalSnapshot> {
  const empty: EvalSnapshot = { availability, cases: [], results: {}, report: "missing" };
  const directory = process.env.POOKA_EVAL_WORK_DIR;
  if (!directory) return empty;
  try {
    const report = object(
      JSON.parse(await readLocal(path.join(workDir(), "latest.json"), maxBytes)),
    );
    const { cases, shapes } = await localCatalog();
    const results = reportResults(report, cases, undefined, shapes);
    return {
      availability,
      cases: cases.filter((item) => item.id in results),
      results,
      report: "loaded",
    };
  } catch (error) {
    return {
      ...empty,
      report: (error as NodeJS.ErrnoException)?.code === "ENOENT" ? "missing" : "invalid",
    };
  }
}

export async function snapshot(): Promise<EvalSnapshot> {
  let conn: Connection;
  let cases: EvalCase[];
  try {
    conn = await connection();
    cases = await catalog(conn);
  } catch (error) {
    return offline(error instanceof UpstreamError && error.status === 401 ? "token" : "offline");
  }
  try {
    return {
      availability: "ready",
      cases,
      results: reportResults(await getJson(conn, "/report/latest"), cases, conn.token),
      report: "loaded",
    };
  } catch (error) {
    return {
      availability: "ready",
      cases,
      results: {},
      report: error instanceof UpstreamError && error.status === 404 ? "missing" : "invalid",
    };
  }
}

export async function execute(id: string) {
  if (!label(id, casePattern)) return reply({ error: "사례를 찾을 수 없습니다." }, 404);
  try {
    const conn = await connection();
    const scenario = (await catalog(conn)).find((row) => row.id === id);
    if (!scenario) return reply({ error: "사례를 찾을 수 없습니다." }, 404);
    if (scenario.disposition !== "runner") {
      return reply({ error: "콘솔에서 직접 실행하는 사례가 아닙니다." }, 501);
    }
    const run = await getJson(conn, `/cases/${id}/runs`, "POST");
    if (
      run.schema_version !== 1 ||
      run.case_id !== id ||
      run.stage !== scenario.stage ||
      run.route !== scenario.route ||
      !label(run.run_id, /^[a-f0-9]{32}$/, conn.token)
    ) {
      throw new UpstreamError(502);
    }
    const result = await getJson(conn, `/runs/${run.run_id}${scenario.route}`, "POST");
    if (
      result.schema_version !== 1 ||
      result.run_id !== run.run_id ||
      result.stage !== scenario.stage
    ) {
      throw new UpstreamError(502);
    }
    const observed = result.result ? object(result.result) : {};
    const status =
      result.outcome === "SKIPPED"
        ? "skipped"
        : result.matches_oracle === true
          ? "pass"
          : result.matches_oracle === false
            ? "fail"
            : "error";
    return reply(
      safeResult(
        { ...result, effects: observed.effects, field_names: observed.output_fields },
        scenario,
        status,
        conn.token,
      ),
    );
  } catch (error) {
    const status = error instanceof UpstreamError && error.status >= 400 ? error.status : 503;
    return reply(
      {
        error:
          status === 401
            ? "평가 서버 토큰을 확인할 수 없습니다. 개발 서버 설정을 확인하세요."
            : "평가를 완료하지 못했습니다. 평가 서버 상태를 확인하세요.",
      },
      status,
    );
  }
}
