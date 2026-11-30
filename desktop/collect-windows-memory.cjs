const { execFile, spawn } = require("node:child_process");
const { once } = require("node:events");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { parseArgs, promisify } = require("node:util");

const exec = promisify(execFile);
const scenarios = {
  cold: { label: "cold", seconds: 15, interval: 1 },
  "tray-hidden": { label: "idle", seconds: 60, interval: 1 },
  "workspace-unloaded": { label: "idle", seconds: 60, interval: 1 },
  "xlsx-workload": { label: "workload", seconds: 180, interval: 0.5 },
};
const trayScenarios = ["tray-hidden", "workspace-unloaded"];
const roles = ["electron_main", "electron_helper", "renderer", "gpu", "python", "node", "other"];
const stopReasons = ["duration", "root_exited", "sampler_error", "sampler_timeout"];
const workloadStages = ["openedUtc", "editedUtc", "reviewedUtc", "approvedUtc", "reopenedUtc"];

const matches = (value, pattern) => typeof value === "string" && pattern.test(value);
const count = (value) => Number.isSafeInteger(value) && value >= 0 ? value : null;
const positiveCount = (value) => count(value) > 0 ? value : null;
const numeric = (value) => Number.isFinite(value) && value >= 0 ? value : null;
const checked = (value) => typeof value === "boolean" ? value : null;

function utc(value) {
  if (!matches(value, /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,7})?Z$/)) return null;
  return Number.isFinite(Date.parse(value)) ? new Date(value).toISOString() : null;
}

function writeJson(directory, name, value) {
  fs.mkdirSync(directory, { recursive: true });
  const file = path.join(directory, name);
  const temp = file + "." + process.pid + ".tmp";
  fs.writeFileSync(temp, JSON.stringify(value, null, 2) + "\n", { mode: 0o600 });
  fs.renameSync(temp, file);
}

function readJson(directory, name) {
  try {
    const result = JSON.parse(fs.readFileSync(path.join(directory, name), "utf8").replace(/^\uFEFF/, ""));
    return result && typeof result === "object" && !Array.isArray(result) ? result : null;
  } catch (error) {
    if (error.code === "ENOENT" || error instanceof SyntaxError) return null;
    throw error;
  }
}

function sampleSettings(scenario, seconds, interval) {
  if (!Object.hasOwn(scenarios, scenario)) throw Error("Unknown measurement scenario");
  const defaults = scenarios[scenario];
  seconds = seconds ?? defaults.seconds;
  interval = interval ?? defaults.interval;
  if (!Number.isFinite(seconds) || seconds < 1 || seconds > 86400 ||
      !Number.isFinite(interval) || interval < 0.25 || interval > seconds)
    throw Error("Invalid measurement duration or interval");
  return { label: defaults.label, seconds, interval };
}

async function capture({ output, scenario, pid, seconds, interval }, runSampler = exec) {
  const settings = sampleSettings(scenario, seconds, interval);
  if (!positiveCount(pid)) throw Error("Supply a valid Electron main PID");
  const checkpointDir = fs.mkdtempSync(path.join(os.tmpdir(), "pooka-memory-"));
  const checkpointName = "partial.json";
  try {
    let raw;
    try {
      const { stdout } = await runSampler(process.execPath, [
        path.join(__dirname, "sample-memory.cjs"),
        "--pid", String(pid), "--label", settings.label,
        "--seconds", String(settings.seconds), "--interval", String(settings.interval),
        "--capture-failures", "--checkpoint-file", path.join(checkpointDir, checkpointName),
      ], { windowsHide: true, timeout: Math.ceil(settings.seconds * 1000) + 35_000 });
      raw = JSON.parse(stdout);
    } catch (error) {
      if (!error.killed || error.signal !== "SIGTERM") throw error;
      raw = {
        pid, label: settings.label, requestedSeconds: settings.seconds, intervalSeconds: settings.interval,
        samples: 0, first: null, last: null, peak: null, medianBytes: null,
        ...readJson(checkpointDir, checkpointName),
        stopReason: "sampler_timeout",
      };
    }
    writeJson(output, scenario + ".json", raw);
    return raw;
  } finally {
    fs.rmSync(checkpointDir, { recursive: true, force: true, maxRetries: 3, retryDelay: 100 });
  }
}

function hardware(raw) {
  if (raw?.platform !== "win32" || raw.metric !== "working_set") return null;
  return {
    osBuild: matches(raw.osVersion, /^\d+\.\d+\.\d+(?:\.\d+)?$/) ? raw.osVersion : null,
    architecture: ["x64", "arm64", "ia32"].includes(raw.arch) ? raw.arch : null,
    cpu: matches(raw.cpu, /^(?:AMD|Intel|Qualcomm|Snapdragon|ARM|Microsoft|Virtual|QEMU)\b[a-z\d ().+@_\-®™]{0,119}$/i)
      ? raw.cpu : null,
    logicalCpus: positiveCount(raw.logicalCpus),
    ramBytes: positiveCount(raw.installedMemoryBytes),
  };
}

function runMetadata(run, expected) {
  const profile = run?.profile;
  const document = run?.document;
  return {
    build: {
      tag: matches(run?.tag, /^v\d+\.\d+\.\d+(?:-(?:alpha|beta|rc)[.-]?\d+)?$/) ? run.tag : null,
      sourceCommit: matches(run?.sourceCommit, /^[a-f\d]{40}$/i) ? run.sourceCommit.toLowerCase() : null,
      installerSha256: matches(run?.installerSha256, /^[a-f\d]{64}$/i)
        ? run.installerSha256.toLowerCase() : null,
    },
    profile: {
      kind: profile?.kind === "synthetic" ? "synthetic" : null,
      rooms: count(profile?.rooms),
      messages: count(profile?.messages),
      schedules: count(profile?.schedules),
    },
    document: {
      xlsxFiles: count(document?.xlsxFiles),
      bytes: count(document?.bytes),
      sheets: count(document?.sheets),
      editedCells: count(document?.editedCells),
    },
    concurrentJobs: Object.fromEntries(expected.map((scenario) => [
      scenario, count(run?.concurrentJobs?.[scenario]),
    ])),
    outsideTreeJobs: {
      browser: count(run?.outsideTreeJobs?.browser),
      model: count(run?.outsideTreeJobs?.model),
      other: count(run?.outsideTreeJobs?.other),
    },
  };
}

function scenarioChecks(scenario, input) {
  if (scenario === "cold") return { workspaceReadyUtc: utc(input?.workspaceReadyUtc) };
  if (scenario === "xlsx-workload")
    return Object.fromEntries(workloadStages.map((key) => [key, utc(input?.[key])]));
  const state = scenario === "tray-hidden"
    ? ["windowHidden", "workspaceServiceAlive"]
    : ["workspaceReleased"];
  return {
    ...Object.fromEntries([...state, "pythonServiceAlive", "sameProfile"].map(
      (key) => [key, checked(input?.[key])],
    )),
    occurrencesPosted: count(input?.occurrencesPosted),
    duplicatePosts: count(input?.duplicatePosts),
  };
}

function validObservation(observation) {
  return numeric(observation?.elapsedMs) !== null && count(observation.bytes) !== null &&
    Array.isArray(observation.members) && observation.members.length > 0 &&
    observation.members.length === observation.processes &&
    observation.members.every((member) => roles.includes(member?.role) && count(member.bytes) !== null) &&
    observation.members.filter((member) => member.role === "electron_main").length === 1 &&
    observation.members.reduce((sum, member) => sum + member.bytes, 0) === observation.bytes;
}

function summarizeScenario(scenario, raw, input, environment) {
  const issues = [];
  const checks = scenarioChecks(scenario, input);
  const startedUtc = utc(raw?.startedUtc);
  const elapsedMs = count(raw?.elapsedMs);
  const samples = count(raw?.samples);
  const requestedSeconds = numeric(raw?.requestedSeconds);
  const intervalSeconds = numeric(raw?.intervalSeconds);
  const stopReason = stopReasons.includes(raw?.stopReason) ? raw.stopReason : null;
  const lastSampleMs = numeric(raw?.last?.elapsedMs);
  const medianBytes = numeric(raw?.medianBytes);
  const windowsHardware = hardware(raw);
  const observations = [raw?.first, raw?.last, raw?.peak];
  const evidence = [raw ? scenario + ".json" : null, input ? "checks.json" : null].filter(Boolean);

  if (stopReason === "root_exited") issues.push("main_pid_exited");
  if (stopReason === "sampler_error" || stopReason === "sampler_timeout") issues.push(stopReason);
  if (!windowsHardware || raw.label !== scenarios[scenario].label || !stopReason ||
      !startedUtc || elapsedMs === null || samples === null || !requestedSeconds || !intervalSeconds)
    issues.push("missing_sampler_evidence");
  const durationIncomplete = [elapsedMs, lastSampleMs].some(
    (ms) => ms !== null && ms + 1 < requestedSeconds * 1000,
  );
  if (stopReason === "duration" && (durationIncomplete || (samples !== null && samples < 2)))
    issues.push("ended_early");
  if (samples > 0 && (!observations.every(validObservation) ||
      (medianBytes === null && stopReason !== "sampler_timeout") ||
      medianBytes > raw.peak.bytes || observations.some((item) => item.elapsedMs > elapsedMs) ||
      raw.peak.bytes < Math.max(raw.first.bytes, raw.last.bytes)))
    issues.push("invalid_observations");

  if (environment === "physical" && requestedSeconds !== null) {
    const settings = scenarios[scenario];
    if (intervalSeconds !== settings.interval ||
        (scenario !== "xlsx-workload" && requestedSeconds !== settings.seconds))
      issues.push("unexpected_sampling_window");
  }
  if (Object.values(checks).includes(null)) issues.push("missing_scenario_checks");
  if (Object.values(checks).includes(false)) issues.push("scenario_check_failed");
  if (scenario === "cold" && checks.workspaceReadyUtc && checks.workspaceReadyUtc < startedUtc)
    issues.push("invalid_readiness_time");
  if (trayScenarios.includes(scenario) && checks.occurrencesPosted !== null && checks.duplicatePosts !== null &&
      (checks.occurrencesPosted !== 1 || checks.duplicatePosts !== 0))
    issues.push("unexpected_checklist_posts");
  if (trayScenarios.includes(scenario) && observations.every(validObservation)) {
    for (const sample of observations) {
      const hasPython = sample.members.some((member) => member.role === "python");
      const hasNode = sample.members.some((member) => member.role === "node");
      if (!hasPython || hasNode !== (scenario === "tray-hidden")) {
        issues.push("sampled_state_mismatch");
        break;
      }
    }
  }
  if (scenario === "xlsx-workload" && startedUtc && requestedSeconds && elapsedMs !== null &&
      workloadStages.every((key) => checks[key])) {
    const timeline = [startedUtc, ...workloadStages.map((key) => checks[key])].map(Date.parse);
    if (timeline.some((time, i) => i > 0 && time < timeline[i - 1]))
      issues.push("invalid_workload_timeline");
    if (timeline.at(-1) > timeline[0] + Math.min(elapsedMs, requestedSeconds * 1000) &&
        !issues.includes("ended_early"))
      issues.push("ended_early");
  }

  let validity = "normal";
  if (issues.includes("main_pid_exited")) validity = "main_pid_exited";
  else if (issues.includes("ended_early")) validity = "ended_early";
  else if (issues.length) validity = "evidence_missing";
  const peak = validObservation(raw?.peak) ? [...raw.peak.members].sort((a, b) => b.bytes - a.bytes) : [];

  return {
    scenario, validity, issues, checks, evidence,
    hardware: windowsHardware,
    sampling: {
      startedUtc, samples, elapsedMs, requestedSeconds, intervalSeconds, stopReason,
      medianBytes,
      peakBytes: peak.length ? raw.peak.bytes : null,
      peakProcessRole: peak[0]?.role ?? null,
      peakProcesses: peak.map(({ role, bytes }) => ({ role, bytes })),
    },
  };
}

function summarize(output, environment) {
  if (!["ci", "physical"].includes(environment)) throw Error("Use --environment ci or physical");
  const expected = environment === "ci" ? trayScenarios : Object.keys(scenarios);
  const run = readJson(output, "run.json");
  const input = readJson(output, "checks.json");
  const metadata = runMetadata(run, expected);
  const checkKeys = environment === "ci"
    ? ["installedSmokePassed", "traySmokePassed", "appExited", "temporaryProfileRemoved", "runnerCleanupPassed"]
    : ["startAtLogin", "approvedWorkbookReopened"];
  const checks = Object.fromEntries(checkKeys.map((key) => [key, checked(input?.run?.[key])]));
  const raw = expected.map((scenario) => readJson(output, scenario + ".json"));
  const entries = expected.map((scenario, i) => summarizeScenario(
    scenario, raw[i], input?.[scenario], environment,
  ));
  const issues = [];
  if (!(metadata.build.tag || metadata.build.sourceCommit) || !metadata.build.installerSha256)
    issues.push("missing_build_identity");
  for (const key of ["profile", "document", "concurrentJobs", "outsideTreeJobs"])
    if (Object.values(metadata[key]).includes(null)) issues.push("missing_" + key);
  if (environment === "physical" && Object.values(metadata.document).some((value) => value === 0))
    issues.push("missing_xlsx_workload");
  if (Object.values(checks).includes(null)) issues.push("missing_run_checks");
  if (Object.values(checks).includes(false)) issues.push("run_check_failed");
  if (entries.some((entry) => !entry.hardware || Object.values(entry.hardware).includes(null)))
    issues.push("missing_hardware");
  if (new Set(entries.filter((entry) => entry.hardware).map((entry) =>
    JSON.stringify(entry.hardware))).size > 1) issues.push("inconsistent_hardware");
  if (environment === "physical") {
    if (raw.some((sample) => !positiveCount(sample?.pid) || sample.pid !== raw[0]?.pid))
      issues.push("inconsistent_main_pid");
    if (entries.some(({ sampling }, i) => {
      if (i === 0) return false;
      const previous = entries[i - 1].sampling;
      return previous.elapsedMs !== null &&
        Date.parse(sampling.startedUtc) < Date.parse(previous.startedUtc) + previous.elapsedMs;
    })) issues.push("invalid_scenario_order");
    if (entries.some(({ hardware }) => hardware?.architecture !== "x64" ||
      hardware.ramBytes < 7 * 1024 ** 3 || hardware.ramBytes > 8 * 1024 ** 3))
      issues.push("unexpected_physical_hardware");
  }
  if (entries.some((entry) => entry.validity !== "normal")) issues.push("invalid_scenarios");

  const result = {
    schemaVersion: 1,
    environment,
    metric: "working_set",
    valid: issues.length === 0,
    issues,
    ...metadata,
    checks,
    evidence: [run ? "run.json" : null, input ? "checks.json" : null].filter(Boolean),
    scenarios: entries,
  };
  writeJson(output, "summary.json", result);
  return result;
}

async function launchCold(executable, profile) {
  if (!executable || !profile) throw Error("Supply --executable and a disposable --profile for cold capture");
  const app = spawn(path.resolve(executable), ["--user-data-dir=" + path.resolve(profile)], {
    detached: true,
    stdio: "ignore",
  });
  await once(app, "spawn");
  app.unref();
  console.log("Electron main PID: " + app.pid);
  return app.pid;
}

async function main() {
  const { values, positionals } = parseArgs({
    allowPositionals: true,
    options: Object.fromEntries(
      ["output", "scenario", "pid", "executable", "profile", "seconds", "interval", "environment"]
        .map((key) => [key, { type: "string" }]),
    ),
  });
  const [command] = positionals;
  if (!values.output || positionals.length !== 1) throw Error("Use capture or summarize with --output");
  if (command === "summarize") {
    if (!summarize(values.output, values.environment).valid) process.exitCode = 1;
    return;
  }
  if (command !== "capture") throw Error("Use capture or summarize with --output");
  if (process.platform !== "win32") throw Error("Capture requires Windows CIM");
  const seconds = values.seconds === undefined ? undefined : Number(values.seconds);
  const interval = values.interval === undefined ? undefined : Number(values.interval);
  sampleSettings(values.scenario, seconds, interval);
  let pid = Number(values.pid);
  if (values.scenario === "cold") {
    if (values.pid !== undefined) throw Error("Cold capture launches the installed executable");
    pid = await launchCold(values.executable, values.profile);
  } else if (values.executable || values.profile) {
    throw Error("Use --pid for tray and XLSX captures");
  }
  const result = await capture({ output: values.output, scenario: values.scenario, pid, seconds, interval });
  if (result.stopReason !== "duration") process.exitCode = 1;
}

if (require.main === module)
  main().catch((error) => {
    console.error(error.message);
    process.exitCode = 1;
  });

module.exports = { capture, summarize, writeJson };
