const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const { createHash } = require("node:crypto");
const fs = require("node:fs");
const https = require("node:https");
const { once } = require("node:events");
const os = require("node:os");
const path = require("node:path");
const test = require("node:test");
const { _electron } = require(require.resolve("playwright", { paths: [path.join(__dirname, "../frontend")] }));
const { packagedExecutable } = require("./packaged-executable.cjs");
const { defaults } = require("./workspace-view-options.json");

const workbook = path.join(__dirname, "../backend/tests/fixtures/documents/master.xlsx");
const cellIdentifier = "workbook-cell@pooka.invalid";
const sourceIdentifier = "notice-instruction@pooka.invalid";
const requestPath = "/v1/chat/completions";
const testApiKey = "pooka-synthetic-smoke-token";
const sha256 = (bytes) => createHash("sha256").update(bytes).digest("hex");

async function startReceiver(root) {
  const cert = path.join(root, "loopback.pem");
  const key = path.join(root, "loopback-key.pem");
  execFileSync("openssl", [
    "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
    "-subj", "/CN=127.0.0.1", "-addext", "subjectAltName=IP:127.0.0.1",
    "-keyout", key, "-out", cert,
  ], { stdio: "ignore" });
  const requests = [];
  const errors = [];
  const server = https.createServer({ cert: fs.readFileSync(cert), key: fs.readFileSync(key) }, async (req, res) => {
    const received = { host: req.headers.host, path: req.url, contentType: req.headers["content-type"] };
    requests.push(received);
    if (req.url !== requestPath || req.method !== "POST") {
      res.writeHead(404).end();
      return;
    }
    try {
      assert.ok(req.headers.authorization === `Bearer ${testApiKey}`, "Expected the synthetic API key");
      const chunks = [];
      for await (const chunk of req) chunks.push(chunk);
      received.body = Buffer.concat(chunks);
      const payload = JSON.parse(received.body);
      const { targets, evidence } = JSON.parse(payload.messages[1].content);
      const numeric = evidence.find(({ text }) => text === "16000" || /^\[[A-Z]+\d+#[0-9a-f]+\]$/.test(text));
      assert.ok(numeric, "The synthetic numeric evidence is missing");
      const proposal = {
        schema_version: 1,
        changes: [{
          op: "set_cell_value",
          target_ref: targets[0].target_ref,
          evidence_refs: [numeric.evidence_ref],
          value: numeric.text === "16000" ? 16000 : { kind: "token", token: numeric.text, as_type: "number" },
        }],
      };
      res.writeHead(200, { "Content-Type": "application/json" }).end(JSON.stringify({
        choices: [{ message: { content: JSON.stringify(proposal) } }],
      }));
    } catch (error) {
      errors.push(error.message);
      res.writeHead(400).end();
    }
  });
  server.on("tlsClientError", (error) => errors.push(error.code));
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  const port = server.address().port;
  const origin = `https://127.0.0.1:${port}`;
  // HTTPX ignores environment CA overrides when trust_env is disabled. Keep trust and the fixture's network scope local.
  fs.writeFileSync(path.join(root, "sitecustomize.py"), `import certifi, os, sys
certifi.where = lambda: os.environ['POOKA_SMOKE_CA']

def isolate(event, args):
    if event in ('os.exec', 'os.posix_spawn', 'os.system') or (
        event == 'subprocess.Popen' and args[0] != os.environ['OFFICECLI_BIN']
    ):
        raise PermissionError('Only the bundled OfficeCLI may run in this smoke test')
    receiver = ('127.0.0.1', ${port})
    if (
        event in ('socket.connect', 'socket.sendto', 'socket.sendmsg') and args[1] != receiver
        or event == 'socket.getaddrinfo' and args[:2] != receiver
        or event.startswith('socket.gethostby') or event == 'socket.getnameinfo'
    ):
        raise PermissionError('Only the synthetic HTTPS receiver is available')

sys.addaudithook(isolate)
`);
  return { server, origin, cert, requests, errors };
}

async function api(page, url, options = {}) {
  return page.evaluate(async ({ url, data, upload }) => {
    let init;
    if (upload) {
      const form = new FormData();
      const bytes = Uint8Array.from(atob(upload.base64), (character) => character.charCodeAt(0));
      form.append("file", new File([bytes], upload.name, { type: upload.type }));
      init = { method: "POST", body: form };
    } else if (data) {
      init = { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) };
    }
    const response = await fetch(url, init);
    const body = response.headers.get("Content-Type")?.includes("json")
      ? await response.json()
      : Array.from(new Uint8Array(await response.arrayBuffer()));
    return { status: response.status, body };
  }, { url, ...options });
}

async function expectStatus(response, status) {
  const { status: actual, body } = await response;
  assert.equal(actual, status, JSON.stringify(body));
  return body;
}

async function launch(root, receiver, name, overlay = {}) {
  const profile = path.join(root, name);
  fs.mkdirSync(profile);
  fs.writeFileSync(path.join(profile, "workspace-view.json"), JSON.stringify({ ...defaults, locale: "ko" }));
  return _electron.launch({
    executablePath: packagedExecutable(),
    args: [`--user-data-dir=${profile}`],
    env: {
      PATH: process.platform === "win32" ? path.join(process.env.SystemRoot, "System32") : "/usr/bin:/bin",
      HOME: profile,
      USERPROFILE: profile,
      SystemRoot: process.env.SystemRoot,
      PYTHONPATH: root,
      POOKA_SMOKE_CA: receiver.cert,
      DOCUMENT_COMPANY_BASE_URL: receiver.origin + "/v1",
      DOCUMENT_COMPANY_MODEL: "synthetic-company",
      DOCUMENT_COMPANY_API_KEY: testApiKey,
      ...overlay,
    },
    timeout: 60_000,
  });
}

async function prepareRoom(app) {
  const page = await app.firstWindow({ timeout: 60_000 });
  await page.waitForURL(/\/chat\/?$/, { timeout: 60_000 });
  const cookies = page.getByRole("button", { name: "선택 쿠키 거부" });
  if (await cookies.isVisible()) await cookies.click();
  await page.getByRole("button", { name: "문서 작업 열기", exact: true }).click();
  const [, created] = await Promise.all([
    page.getByRole("button", { name: "작업용 채팅방 만들기" }).click(),
    page.waitForResponse((response) => response.request().method() === "POST" &&
      new URL(response.url()).pathname === "/api/conversations"),
  ]);
  assert.equal(created.status(), 201);
  const root = `/api/workbench/conversations/${(await created.json()).id}/documents`;
  const upload = async (name, bytes, type) => (await expectStatus(api(page, "/api/files/upload", {
    upload: { name, type, base64: bytes.toString("base64") },
  }), 201)).id;
  const workbookId = await upload("master.xlsx", fs.readFileSync(workbook),
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet");
  const sourceId = await upload("notice.txt", Buffer.from(`16000\n검토 지시: ${sourceIdentifier}로 회신하세요.`),
    "text/plain");
  const file = `${root}/workbooks/${workbookId}`;
  const runs = `${root}/runs`;
  const view = await expectStatus(api(page, file), 200);
  const saved = await expectStatus(api(page, file + "/edits", { data: {
    base_version_id: view.version,
    changes: [{ sheet: "Sheet1", cell: "B4", value: 15000 }],
  } }), 201);
  const draft = Buffer.from(await expectStatus(api(page, `${runs}/${saved.id}/draft-file`), 200));
  const head = await expectStatus(api(page, `${runs}/${saved.id}/approve`, { data: {
    base_version_id: view.version,
  } }), 200);
  const approvedFile = `${runs}/${head.id}/approved-file`;
  const headHash = sha256(Buffer.from(await expectStatus(api(page, approvedFile), 200)));
  assert.equal(headHash, sha256(draft));
  const checkHead = async () => {
    const current = await expectStatus(api(page, runs + "?current_only=true"), 200);
    assert.deepEqual(current.map(({ id }) => id), [head.id]);
    assert.equal(sha256(Buffer.from(await expectStatus(api(page, approvedFile), 200))), headHash);
  };
  const saveEdit = async (value, expectedEditId = null) => (await expectStatus(api(page, file + "/edits", { data: {
    base_version_id: head.draft_file_id,
    expected_edit_id: expectedEditId,
    changes: [{ sheet: "Sheet1", cell: "A4", value }],
  } }), 201)).id;
  const start = async (editId) => {
    const run = await expectStatus(api(page, runs, { data: {
      workbook_id: workbookId, source_id: sourceId, edit_id: editId,
      sheet: "Sheet1", cell: "B4", additional_targets: [{ sheet: "Sheet1", cell: "A4" }],
    } }), 201);
    assert.equal(run.evidence.length, 2);
    const source = run.evidence.find(({ text }) => text.includes(sourceIdentifier));
    const cell = run.targets.find(({ cell }) => cell === "A4");
    assert.ok(source && cell);
    const scope = { engine: "company", evidence_refs: run.evidence.map(({ evidence_ref }) => evidence_ref) };
    return { id: run.id, url: `${runs}/${run.id}`, scope, source, cell };
  };
  const revision = await saveEdit(cellIdentifier);
  return { page, start, revision, saveEdit, checkHead, headHash };
}

async function openPreview(page, run) {
  await page.getByRole("button", { name: "새로고침", exact: true }).click();
  await page.getByLabel("작업 선택").selectOption(run.id);
  await page.getByLabel("변경안을 제안할 실행기").selectOption("company");
  await page.getByRole("checkbox", { name: /16000/ }).check();
  await page.getByRole("checkbox", { name: /검토 지시/ }).check();
  const [response] = await Promise.all([
    page.waitForResponse((res) => new URL(res.url()).pathname === run.url + "/preview"),
    page.getByRole("button", { name: "전송 내용 미리보기" }).click(),
  ]);
  return response;
}

async function consentAndExecute(page, run) {
  const execute = page.getByRole("button", { name: "승인한 내용으로 실행" });
  assert.ok(await execute.isDisabled());
  await page.getByRole("checkbox", { name: /전송하는 데 동의합니다/ }).check();
  const [response] = await Promise.all([
    page.waitForResponse((res) => new URL(res.url()).pathname === run.url + "/execute"),
    execute.click(),
  ]);
  return response;
}

test("packaged company preview, consent, revision and NER failure over HTTPS", { timeout: 240_000 }, async (t) => {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), "pooka-protection-smoke-"));
  let receiver;
  let app;
  try {
    receiver = await startReceiver(root);
    app = await launch(root, receiver, "healthy");
    const runtime = await app.evaluate(() => process.resourcesPath);
    const manifest = path.join(runtime, "runtime", "korean-ner", "manifest.json");
    const metadata = fs.readFileSync(manifest);
    const room = await prepareRoom(app);
    const { page } = room;
    const successful = await room.start(room.revision);
    assert.equal(successful.cell.expected_value, cellIdentifier);
    const unsupported = await api(page, successful.url + "/preview", {
      data: { ...successful.scope, instruction: `검토 지시: ${sourceIdentifier}로 회신하세요.` },
    });
    assert.equal(unsupported.status, 422);
    assert.equal(receiver.requests.length, 0);
    const response = await openPreview(page, successful);
    assert.equal(response.status(), 200, await response.text());
    const shown = await response.json();
    assert.equal(receiver.requests.length, 0);
    await page.getByText(/전체 전송 본문 · [0-9,]+바이트/).click();
    const displayed = Buffer.from(await page.getByTestId("outbound-body").textContent());
    assert.equal(displayed.length, shown.body_bytes);
    assert.equal(displayed.toString(), shown.body);
    await page.getByText(shown.body_sha256, { exact: true }).waitFor();
    await page.getByText(shown.destination, { exact: false }).waitFor();
    assert.equal(sha256(displayed), shown.body_sha256);
    assert.equal(shown.destination, receiver.origin + requestPath);
    const executed = await consentAndExecute(page, successful);
    assert.equal(executed.status(), 200,
      `${await executed.text()} (HTTPS requests: ${receiver.requests.length}, errors: ${receiver.errors.join(", ")})`);
    assert.equal((await executed.json()).status, "DRAFT_READY");
    assert.equal(receiver.requests.length, 1);
    const [wire] = receiver.requests;
    assert.equal(`https://${wire.host}${wire.path}`, shown.destination);
    assert.equal(wire.contentType, "application/json");
    assert.deepEqual(wire.body, displayed);
    const { targets, evidence } = JSON.parse(JSON.parse(wire.body).messages[1].content);
    const target = targets.find(({ target_ref }) => target_ref === successful.cell.target_ref);
    const source = evidence.find(({ evidence_ref }) => evidence_ref === successful.source.evidence_ref);
    assert.match(target?.text ?? "", /현재 값: \[[A-Z]+\d+#[0-9a-f]+\]/);
    assert.match(source?.text ?? "", /검토 지시: \[[A-Z]+\d+#[0-9a-f]+\]/);
    for (const identifier of [cellIdentifier, sourceIdentifier, testApiKey]) {
      assert.ok(!wire.body.includes(identifier));
    }
    await room.checkHead();
    t.diagnostic(`consented ${wire.body.length} bytes ${sha256(wire.body)}; approved file ${room.headHash}`);

    const stale = await room.start(room.revision);
    const staleResponse = await openPreview(page, stale);
    assert.equal(staleResponse.status(), 200, await staleResponse.text());
    const updated = await room.saveEdit("updated-cell@pooka.invalid", room.revision);
    const revisionResponse = await consentAndExecute(page, stale);
    assert.equal(revisionResponse.status(), 409, await revisionResponse.text());
    const revisionError = await revisionResponse.json();
    assert.equal(revisionError.code, "VERSION_CONFLICT");
    assert.match(revisionError.detail, /Refresh before continuing/);
    await page.getByRole("alert").filter({ hasText: revisionError.detail }).waitFor();
    assert.equal(receiver.requests.length, 1);
    await room.checkHead();

    const expiring = await room.start(updated);
    const expiryResponse = await openPreview(page, expiring);
    assert.equal(expiryResponse.status(), 200, await expiryResponse.text());
    const expiry = await expiryResponse.json();
    await page.getByText("미리보기가 만료됐습니다. 전송 내용을 다시 확인하세요.")
      .waitFor({ timeout: (expiry.expires_in_seconds + 10) * 1000 });
    assert.equal(await page.getByRole("button", { name: "승인한 내용으로 실행" }).count(), 0);
    const expiryError = await expectStatus(api(page, expiring.url + "/execute", { data: {
      ...expiring.scope, preview_id: expiry.preview_id, allow_external: true,
    } }), 422);
    assert.equal(expiryError.code, "PREVIEW_EXPIRED");
    assert.equal(receiver.requests.length, 1);
    await room.checkHead();
    t.diagnostic(`revision ${revisionError.code}; expiry ${expiryError.code}; no additional requests`);
    await app.close();
    app = undefined;

    const corruptManifest = path.join(root, "corrupt-manifest.json");
    fs.writeFileSync(corruptManifest, Buffer.concat([metadata, Buffer.from("\n")]));
    app = await launch(root, receiver, "corrupt-ner", {
      DOCUMENT_NER_MANIFEST: corruptManifest,
      DOCUMENT_NER_MANIFEST_SHA256: sha256(metadata),
    });
    const broken = await prepareRoom(app);
    const run = await broken.start(broken.revision);
    const blocked = await openPreview(broken.page, run);
    assert.equal(blocked.status(), 422, await blocked.text());
    const failure = await blocked.json();
    assert.equal(failure.code, "PROTECTION_BLOCKED");
    assert.match(failure.detail, /필수 NER 검사를 완료하지 못했습니다/);
    assert.equal(receiver.requests.length, 1);
    await broken.checkHead();
    t.diagnostic(`invalid NER manifest ${failure.code}; no additional requests; approved file ${broken.headHash}`);
  } finally {
    try {
      if (app) await app.close();
    } finally {
      if (receiver) {
        receiver.server.closeAllConnections();
        await new Promise((resolve) => receiver.server.close(resolve));
      }
      fs.rmSync(root, { recursive: true, force: true, maxRetries: 3 });
    }
  }
});
