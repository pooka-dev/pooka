/* Read-only developer measurement. No application telemetry or additional packages. */
const { execFile } = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const { parseArgs, promisify } = require("node:util");
const { setTimeout: delay } = require("node:timers/promises");

const exec = promisify(execFile);

const WINDOWS_SNAPSHOT = [
  "$ErrorActionPreference = 'Stop'",
  "[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)",
  "$items = Get-CimInstance Win32_Process -Property ProcessId,ParentProcessId,WorkingSetSize,CreationDate,Name",
  "$rows = @($items | Select-Object ProcessId,ParentProcessId,WorkingSetSize,Name,@{n='startMs';e={if ($_.CreationDate) {([DateTimeOffset]$_.CreationDate).ToUnixTimeMilliseconds()}}})",
  "ConvertTo-Json -Compress -InputObject $rows",
].join("; ");

function parseMac(raw) {
  return raw
    .trim()
    .split(/\r?\n/)
    .map((line) => {
      const fields = line
        .trim()
        .match(/^(\d+)\s+(\d+)\s+(\d+)\s+(\S+)\s+(.+?\b\d{4})\s+(.+)$/);
      if (!fields) throw Error("Unexpected macOS ps output");
      return {
        pid: Number(fields[1]),
        parent: Number(fields[2]),
        bytes: Number(fields[3]) * 1024,
        startMs: Date.parse(fields[5]),
        name: fields[6].split("/").pop(),
        zombie: fields[4].startsWith("Z"),
      };
    });
}

function parseWindows(raw) {
  const rows = JSON.parse(raw.trim().replace(/^\uFEFF/, ""));
  if (!Array.isArray(rows)) throw Error("Unexpected Windows process list");
  return rows.map((p) => ({
    pid: p.ProcessId,
    parent: p.ParentProcessId,
    bytes: p.WorkingSetSize,
    startMs: p.startMs,
    name: p.Name,
  }));
}

async function processTable() {
  const options = {
    timeout: 15_000,
    maxBuffer: 8 * 1024 ** 2,
    windowsHide: true,
  };
  if (process.platform === "darwin") {
    const { stdout } = await exec(
      "/bin/ps",
      ["-axo", "pid=,ppid=,rss=,state=,lstart=,comm="],
      {
        ...options,
        env: { ...process.env, LC_ALL: "C" },
      },
    );
    return parseMac(stdout);
  }
  if (process.platform === "win32") {
    const { stdout } = await exec(
      "powershell.exe",
      ["-NoProfile", "-NonInteractive", "-Command", WINDOWS_SNAPSHOT],
      options,
    );
    return parseWindows(stdout);
  }
  throw Error("Supported operating systems are macOS and Windows");
}

function processRole(row, rootPid) {
  if (row.pid === rootPid) return "electron_main";
  const name = (row.name || "").toLowerCase().replace(/\.exe$/, "");
  if (/^python([0-9.]+)?$/.test(name)) return "python";
  if (name === "node") return "node";
  if (name.includes("helper (renderer)")) return "renderer";
  if (name.includes("helper (gpu)")) return "gpu";
  if (
    name.includes("helper") ||
    ["electron", "pooka", "agent kit"].includes(name)
  )
    return "electron_helper";
  return "other";
}

function treeSample(rows, rootPid, previousStart) {
  const root = rows.find((row) => row.pid === rootPid);
  if (
    !root ||
    root.zombie ||
    (previousStart !== undefined && root.startMs !== previousStart)
  )
    return null;
  const children = new Map();
  for (const row of rows) {
    if (!children.has(row.parent)) children.set(row.parent, []);
    children.get(row.parent).push(row);
  }
  const visited = new Set();
  const pending = [root];
  let bytes = 0;
  const members = [];
  while (pending.length) {
    const row = pending.pop();
    if (row.zombie || visited.has(row.pid)) continue;
    if (
      !Number.isSafeInteger(row.bytes) ||
      row.bytes < 0 ||
      !Number.isFinite(row.startMs)
    ) {
      throw Error("Could not read memory or creation time for an app process");
    }
    visited.add(row.pid);
    bytes += row.bytes;
    members.push({ role: processRole(row, rootPid), bytes: row.bytes });
    for (const child of children.get(row.pid) || []) {
      // Windows retains the original parent PID even when a process is reparented.
      if (!Number.isFinite(child.startMs) || child.startMs >= row.startMs)
        pending.push(child);
    }
  }
  return { startMs: root.startMs, bytes, processes: visited.size, members };
}

async function main() {
  const { values } = parseArgs({
    options: {
      pid: { type: "string" },
      label: { type: "string" },
      seconds: { type: "string", default: "15" },
      interval: { type: "string", default: "1" },
      "capture-failures": { type: "boolean" },
      "checkpoint-file": { type: "string" },
    },
  });
  const pid = Number(values.pid);
  const seconds = Number(values.seconds);
  const interval = Number(values.interval);
  if (
    !Number.isSafeInteger(pid) ||
    pid <= 0 ||
    !["cold", "idle", "workload"].includes(values.label) ||
    !Number.isFinite(seconds) ||
    seconds < 1 ||
    seconds > 86400 ||
    !Number.isFinite(interval) ||
    interval < 0.25 ||
    interval > seconds
  ) {
    throw Error(
      "Usage: node desktop/sample-memory.cjs --pid <Electron main PID> --label cold|idle|workload [--seconds 15] [--interval 1]",
    );
  }

  const checkpointFile = values["checkpoint-file"];
  const result = await sampleMemory({
    pid, label: values.label, seconds, interval,
    captureFailures: values["capture-failures"],
  }, {
    checkpoint: checkpointFile && ((partial) => {
      const temp = checkpointFile + ".tmp";
      fs.writeFileSync(temp, JSON.stringify(partial), { mode: 0o600 });
      fs.renameSync(temp, checkpointFile);
    }),
  });
  process.stdout.write(JSON.stringify(result, null, 2) + "\n");
}

async function platformInfo() {
  const processors = os.cpus();
  return {
    platform: process.platform,
    osVersion: process.platform === "darwin"
      ? (await exec("/usr/bin/sw_vers", ["-productVersion"])).stdout.trim()
      : os.release(),
    arch: os.arch(),
    cpu: processors[0]?.model,
    logicalCpus: processors.length,
    installedMemoryBytes: os.totalmem(),
    metric: process.platform === "darwin" ? "rss" : "working_set",
  };
}

async function sampleMemory(
  { pid, label, seconds, interval, captureFailures = false },
  { readProcesses = processTable, now = () => performance.now(), sleep = delay, checkpoint } = {},
) {
  const startedUtc = new Date().toISOString();
  const begin = now();
  const deadline = begin + seconds * 1000;
  const totals = [];
  let first, last, peak;
  let identity;
  let platform;
  let stopReason = "duration";
  const evidence = () => ({
    label, pid, startedUtc, stopReason,
    elapsedMs: Math.round(now() - begin),
    requestedSeconds: seconds,
    intervalSeconds: interval,
    samples: totals.length,
    first: first ?? null,
    last: last ?? null,
    peak: peak ?? null,
  });

  for (;;) {
    const captured = now();
    let sample;
    try {
      sample = treeSample(await readProcesses(), pid, identity);
    } catch (error) {
      if (!captureFailures) throw error;
      stopReason = "sampler_error";
      break;
    }
    if (!sample) {
      if (!first && !captureFailures) throw Error("The specified PID does not exist");
      stopReason = "root_exited";
      break;
    }
    identity = sample.startMs;
    const observedAt = now();
    last = {
      elapsedMs: Math.round(observedAt - begin),
      bytes: sample.bytes,
      processes: sample.processes,
      members: sample.members,
    };
    if (!first) first = last;
    if (!peak || last.bytes > peak.bytes) peak = last;
    totals.push(last.bytes);
    if (checkpoint) {
      platform ??= await platformInfo();
      checkpoint({ ...evidence(), ...platform, medianBytes: null });
    }
    if (observedAt >= deadline && totals.length >= 2) break;
    const next = captured + interval * 1000;
    await sleep(Math.max(0, Math.min(next, deadline) - now()));
  }

  const recorded = evidence();
  const sorted = totals.sort((a, b) => a - b);
  const middle = Math.floor(sorted.length / 2);
  let median = null;
  if (sorted.length)
    median = sorted.length % 2
      ? sorted[middle]
      : (sorted[middle - 1] + sorted[middle]) / 2;
  return { ...recorded, ...(platform ?? await platformInfo()), medianBytes: median };
}

if (require.main === module)
  main().catch((err) => {
    console.error(err.message);
    process.exitCode = 1;
  });
module.exports = { parseMac, parseWindows, treeSample, sampleMemory };
