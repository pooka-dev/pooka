const assert = require("node:assert/strict");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const test = require("node:test");
const { parseMac, parseWindows, treeSample, sampleMemory } = require("./sample-memory.cjs");
const { capture, summarize, writeJson } = require("./collect-windows-memory.cjs");

test("macOS KiB and Windows byte counters give the same simultaneous tree total", () => {
  const date = "Wed Nov 25 16:09:02 2026";
  const mac = parseMac(
    ` 10 1 32 Ss ${date} /test/pooka\n11 10 21 Ss ${date} /test/private/node\n12 11 5 Ss ${date} /test/python3\n15 1 9 Ss ${date} /test/other`,
  );
  const json = JSON.stringify(
    mac.map((p) => ({
      ProcessId: p.pid,
      ParentProcessId: p.parent,
      WorkingSetSize: p.bytes,
      startMs: p.startMs,
      Name: p.name,
    })),
  );
  for (const list of [mac, parseWindows(json)]) {
    assert.deepEqual(treeSample(list, 10), {
      startMs: Date.parse(date),
      bytes: 58 * 1024,
      processes: 3,
      members: [
        { role: "electron_main", bytes: 32 * 1024 },
        { role: "node", bytes: 21 * 1024 },
        { role: "python", bytes: 5 * 1024 },
      ],
    });
  }
});

test("a reused root or stale parent link cannot include unrelated processes", () => {
  const root = { pid: 7, parent: 7, bytes: 40, startMs: 100 };
  const unrelated = { pid: 8, parent: 7, bytes: 1200, startMs: 15 };
  assert.deepEqual(treeSample([root, unrelated], 7, 100), {
    startMs: 100,
    bytes: 40,
    processes: 1,
    members: [{ role: "electron_main", bytes: 40 }],
  });
  assert.equal(treeSample([root], 7, 15), null);
  assert.equal(treeSample([], 7), null);
  assert.equal(treeSample([{ ...root, zombie: true }], 7), null);
  assert.throws(() => treeSample([{ ...root, bytes: null }], 7));
});

test("Windows pooka executables are recognized as Electron child processes", () => {
  const root = {
    pid: 10,
    parent: 1,
    bytes: 40,
    startMs: 100,
    name: "pooka.exe",
  };
  const child = { ...root, pid: 20, parent: 10 };
  assert.equal(
    treeSample([root, child], 10).members[1].role,
    "electron_helper",
  );
});

test("the sampler captures Windows snapshots and preserves observations on root exit", async () => {
  const root = { ProcessId: 10, ParentProcessId: 1, WorkingSetSize: 40, startMs: 100, Name: "pooka.exe" };
  const options = { pid: 10, label: "idle", seconds: 2, interval: 1, captureFailures: true };
  async function sample(tables) {
    let time = 0;
    return sampleMemory(options, {
      readProcesses: async () => parseWindows(JSON.stringify(tables.shift())),
      now: () => time,
      sleep: async (ms) => { time += ms; },
    });
  }
  const normal = await sample([[root], [{ ...root, WorkingSetSize: 100 }], [root]]);
  assert.equal(normal.stopReason, "duration");
  assert.equal(normal.samples, 3);
  assert.equal(normal.medianBytes, 40);
  assert.equal(normal.peak.bytes, 100);
  const replaced = await sample([[root], [{ ...root, startMs: 200 }]]);
  assert.equal(replaced.stopReason, "root_exited");
  assert.equal(replaced.samples, 1);
  assert.equal(replaced.peak.bytes, 40);
  const absent = await sample([[]]);
  assert.equal(absent.stopReason, "root_exited");
  assert.equal(absent.samples, 0);
  assert.equal(absent.peak, null);
  const broken = await sample([[root]]);
  assert.equal(broken.stopReason, "sampler_error");
  assert.equal(broken.samples, 1);
});

test("a slow first CIM query still leaves two observations across the requested window", async () => {
  let time = 0;
  const root = { pid: 10, parent: 1, bytes: 40, startMs: 100, name: "pooka.exe" };
  const checkpoints = [];
  const result = await sampleMemory({ pid: 10, label: "idle", seconds: 5, interval: 1 }, {
    readProcesses: async () => {
      time += time === 0 ? 6000 : 500;
      return [root];
    },
    now: () => time,
    sleep: async (ms) => { time += ms; },
    checkpoint: (raw) => checkpoints.push(raw),
  });
  assert.equal(result.stopReason, "duration");
  assert.equal(result.samples, 2);
  assert.equal(result.elapsedMs, 6500);
  assert.equal(result.last.elapsedMs, 6500);
  assert.deepEqual(checkpoints.map(({ samples, last }) => [samples, last.elapsedMs]), [[1, 6000], [2, 6500]]);
});

const sampleTime = "2026-11-30T01:02:03.000Z";
const trayTime = "2026-11-30T01:06:00.000Z";
const unloadTime = "2026-11-30T01:10:00.000Z";
const workloadTime = "2026-11-30T01:16:02.000Z";
const mainPid = 1234;
const exampleSecrets = {
  privatePath: "C:\\Users\\fixture\\sample.xlsx",
  secret: "do-not-share-demo-value",
  commandLine: "pooka.exe --user-data-dir=C:\\Users\\fixture",
};

function windowsRaw(label, seconds, interval, withNode, startedUtc) {
  const members = [
    { role: "electron_main", bytes: 100_000_000 },
    { role: "python", bytes: 150_000_000 },
  ];
  if (withNode) members.push({ role: "node", bytes: 80_000_000 });
  const bytes = members.reduce((sum, member) => sum + member.bytes, 0);
  const observation = { elapsedMs: 250, bytes, processes: members.length, members };
  return {
    label, pid: mainPid, platform: "win32", metric: "working_set", startedUtc, stopReason: "duration",
    osVersion: "10.0.26100", arch: "x64", cpu: "AMD EPYC 7763", logicalCpus: 4,
    installedMemoryBytes: 8 * 1024 ** 3, intervalSeconds: interval, requestedSeconds: seconds,
    samples: 2, elapsedMs: seconds * 1000, medianBytes: bytes,
    first: observation, peak: observation, last: { ...observation, elapsedMs: seconds * 1000 },
  };
}

function evidence(t) {
  const output = fs.mkdtempSync(path.join(os.tmpdir(), "pooka-memory-test-"));
  t.after(() => fs.rmSync(output, { recursive: true, force: true }));
  const run = {
    sourceCommit: "a".repeat(40),
    installerSha256: "b".repeat(64),
    profile: { kind: "synthetic", rooms: 1, messages: 0, schedules: 1 },
    document: { xlsxFiles: 1, bytes: 4096, sheets: 1, editedCells: 1 },
    concurrentJobs: { cold: 0, "tray-hidden": 0, "workspace-unloaded": 0, "xlsx-workload": 1 },
    outsideTreeJobs: { browser: 0, model: 0, other: 0 },
    ...exampleSecrets,
  };
  const trayChecks = { pythonServiceAlive: true, sameProfile: true, occurrencesPosted: 1, duplicatePosts: 0 };
  const checks = {
    run: { startAtLogin: true, approvedWorkbookReopened: true, installedSmokePassed: true,
      traySmokePassed: true, appExited: true, temporaryProfileRemoved: true, runnerCleanupPassed: true },
    cold: { workspaceReadyUtc: "2026-11-30T01:02:20.000Z" },
    "tray-hidden": { ...trayChecks, windowHidden: true, workspaceServiceAlive: true },
    "workspace-unloaded": { ...trayChecks, workspaceReleased: true, ...exampleSecrets },
    "xlsx-workload": {
      openedUtc: "2026-11-30T01:16:04.000Z",
      editedUtc: "2026-11-30T01:16:06.000Z",
      reviewedUtc: "2026-11-30T01:16:08.000Z",
      approvedUtc: "2026-11-30T01:16:10.000Z",
      reopenedUtc: "2026-11-30T01:16:11.000Z",
    },
  };
  writeJson(output, "run.json", run);
  writeJson(output, "checks.json", checks);
  writeJson(output, "cold.json", windowsRaw("cold", 15, 1, true, sampleTime));
  writeJson(output, "tray-hidden.json", windowsRaw("idle", 60, 1, true, trayTime));
  writeJson(output, "workspace-unloaded.json", windowsRaw("idle", 60, 1, false, unloadTime));
  writeJson(output, "xlsx-workload.json", windowsRaw("workload", 30, 0.5, true, workloadTime));
  return { output, checks };
}

test("the collector runs the sampler externally and publishes a scoped Windows summary", async (t) => {
  const { output } = evidence(t);
  const raw = { ...windowsRaw("idle", 60, 1, true, trayTime), ...exampleSecrets };
  Object.assign(raw.peak.members[0], exampleSecrets);
  await capture({ output, scenario: "tray-hidden", pid: 1234 }, async (program, args) => {
    assert.equal(program, process.execPath);
    assert.equal(path.basename(args[0]), "sample-memory.cjs");
    assert.deepEqual(args.slice(1, -1), [
      "--pid", "1234", "--label", "idle", "--seconds", "60", "--interval", "1",
      "--capture-failures", "--checkpoint-file",
    ]);
    return { stdout: JSON.stringify(raw) };
  });
  assert.deepEqual(JSON.parse(fs.readFileSync(path.join(output, "tray-hidden.json"))), raw);
  const runFile = path.join(output, "run.json");
  fs.writeFileSync(runFile, "\uFEFF" + fs.readFileSync(runFile, "utf8"));
  const result = summarize(output, "physical");
  assert.equal(result.valid, true);
  assert.equal(result.metric, "working_set");
  assert.equal(result.scenarios.length, 4);
  assert.equal(result.scenarios[1].sampling.peakBytes, 330_000_000);
  assert.equal(result.scenarios[1].sampling.peakProcessRole, "python");
  const json = fs.readFileSync(path.join(output, "summary.json"), "utf8");
  assert.deepEqual(JSON.parse(json), result);
  for (const [key, value] of Object.entries(exampleSecrets)) {
    assert.ok(!json.includes(key));
    assert.ok(!json.includes(JSON.stringify(value)));
  }
  assert.ok(!json.includes(output));
  const ci = summarize(output, "ci");
  assert.equal(ci.valid, true);
  assert.equal(ci.environment, "ci");
  assert.equal(ci.scenarios.length, 2);
});

test("collector timeout keeps completed observations and fails the summary", async (t) => {
  const { output } = evidence(t);
  const raw = windowsRaw("idle", 10, 1, true, trayTime);
  const checkpoint = { ...raw, elapsedMs: 1000, samples: 1, last: raw.first, medianBytes: null };
  let checkpointFile;
  const partial = await capture({ output, scenario: "tray-hidden", pid: mainPid, seconds: 10 },
    async (_program, args) => {
      checkpointFile = args.at(-1);
      fs.writeFileSync(checkpointFile, JSON.stringify(checkpoint));
      fs.writeFileSync(checkpointFile + ".tmp", "{incomplete");
      throw Object.assign(new Error("Timed out"), { killed: true, signal: "SIGTERM" });
    });
  assert.deepEqual(partial, { ...checkpoint, stopReason: "sampler_timeout" });
  assert.deepEqual(JSON.parse(fs.readFileSync(path.join(output, "tray-hidden.json"))), partial);
  assert.equal(fs.existsSync(path.dirname(checkpointFile)), false);
  const result = summarize(output, "ci");
  assert.equal(result.valid, false);
  assert.deepEqual(result.scenarios[0].issues, ["sampler_timeout"]);
  assert.equal(result.scenarios[0].sampling.peakBytes, raw.peak.bytes);

  const empty = await capture({ output, scenario: "tray-hidden", pid: mainPid, seconds: 10 },
    async () => {
      throw Object.assign(new Error("Timed out"), { killed: true, signal: "SIGTERM" });
    });
  assert.equal(empty.stopReason, "sampler_timeout");
  assert.equal(empty.samples, 0);
  assert.equal(summarize(output, "ci").valid, false);
});

test("the summary records root exit and missing evidence without discarding partial samples", (t) => {
  const { output } = evidence(t);
  const raw = windowsRaw("idle", 60, 1, true, trayTime);
  writeJson(output, "tray-hidden.json", {
    ...raw, last: raw.first, elapsedMs: 1000, stopReason: "root_exited", samples: 1,
  });
  fs.writeFileSync(path.join(output, "workspace-unloaded.json"), "{broken");
  const result = summarize(output, "ci");
  assert.equal(result.valid, false);
  assert.deepEqual(result.scenarios.map((entry) => entry.validity), ["main_pid_exited", "evidence_missing"]);
  assert.equal(result.scenarios[0].sampling.samples, 1);
  assert.equal(result.scenarios[0].sampling.peakBytes, 330_000_000);
  assert.ok(result.scenarios[1].issues.includes("missing_sampler_evidence"));
});

test("a short sampler run and a workbook reopened after the window are invalid", (t) => {
  const { output, checks } = evidence(t);
  const raw = windowsRaw("idle", 60, 1, true, trayTime);
  writeJson(output, "tray-hidden.json", { ...raw, last: raw.first });
  checks["xlsx-workload"].reopenedUtc = "2026-11-30T01:16:34.000Z";
  writeJson(output, "checks.json", checks);
  const result = summarize(output, "physical");
  assert.equal(result.valid, false);
  assert.equal(result.scenarios[1].validity, "ended_early");
  assert.equal(result.scenarios[3].validity, "ended_early");
});

test("physical evidence requires the same PID, ordered windows and Windows x64 with about 8 GiB", (t) => {
  const { output } = evidence(t);
  const raw = windowsRaw("idle", 60, 1, false, unloadTime);
  for (const [changes, issue] of [
    [{ pid: 9999 }, "inconsistent_main_pid"],
    [{ pid: null }, "inconsistent_main_pid"],
    [{ startedUtc: "2026-11-30T01:06:30.000Z" }, "invalid_scenario_order"],
    [{ arch: "arm64" }, "unexpected_physical_hardware"],
    [{ installedMemoryBytes: 16 * 1024 ** 3 }, "unexpected_physical_hardware"],
  ]) {
    writeJson(output, "workspace-unloaded.json", { ...raw, ...changes });
    const result = summarize(output, "physical");
    assert.equal(result.valid, false);
    assert.ok(result.issues.includes(issue));
  }
});

test(
  "Windows reads a real process tree from CIM",
  { skip: process.platform !== "win32" },
  async () => {
    const { execFile } = require("node:child_process");
    const { promisify } = require("node:util");
    const { stdout } = await promisify(execFile)(
      process.execPath,
      [
        path.join(__dirname, "sample-memory.cjs"),
        "--pid",
        String(process.pid),
        "--label",
        "idle",
        "--seconds",
        "1",
      ],
      { timeout: 25000 },
    );
    const snapshot = JSON.parse(stdout);
    assert.equal(snapshot.metric, "working_set");
    assert.ok(snapshot.peak.bytes > 0 && snapshot.peak.processes >= 2);
  },
);
