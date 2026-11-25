const assert = require("node:assert/strict");
const test = require("node:test");
const { parseMac, parseWindows, treeSample } = require("./sample-memory.cjs");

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

test(
  "Windows reads a real process tree from CIM",
  { skip: process.platform !== "win32" },
  async () => {
    const { execFile } = require("node:child_process");
    const { promisify } = require("node:util");
    const path = require("node:path");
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
