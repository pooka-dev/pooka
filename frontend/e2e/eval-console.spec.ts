import { expect, test } from "@playwright/test";

const mode = process.env.POOKA_EVAL_E2E;
test.skip(!mode, "Requires the separate loopback evaluation fixture");

test("evaluation console executes registered cases and exports metadata only", async ({ page }) => {
  test.skip(mode !== "online");
  test.setTimeout(120_000);
  await page.goto("/dev/eval");
  await expect(page.getByRole("heading", { name: "평가 콘솔" })).toBeVisible();
  await expect(page.getByText(/평가 서버 연결됨.*마지막 보고서 불러옴/)).toBeVisible();
  const initial = await page.request.get("/api/dev/eval");
  const original = (await initial.json()) as {
    cases: { id: string; disposition: string }[];
    results: Record<string, { status: string }>;
  };
  expect(original.cases.length).toBeGreaterThan(100);
  const runnable = original.cases.filter((item) => item.disposition === "runner").length;
  await page.getByRole("combobox", { name: "자료군", exact: true }).selectOption("web");
  await page
    .getByRole("combobox", { name: "단계 경로", exact: true })
    .selectOption("/schedule/plan");
  const run = page.getByRole("button", { name: "schedule.dst_gap 실행" });
  await expect(run).toBeEnabled();
  await run.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { name: "사례 상세" })).toBeFocused();
  await expect(page.getByText("출력 필드", { exact: true })).toBeVisible();
  await expect(page.getByText(/evals.report --case schedule.dst_gap/)).toBeVisible();
  await page.getByRole("button", { name: "전체 보고서 실행" }).click();
  await expect(page.getByText(`${runnable} / ${runnable}건 확인`)).toBeVisible({
    timeout: 100_000,
  });
  const waiting = page.waitForEvent("download");
  await page.getByRole("button", { name: "보고서 JSON 저장" }).click();
  const file = await waiting;
  expect(file.suggestedFilename()).toBe("pooka-eval-report.json");
  const stream = await file.createReadStream();
  const parts: Buffer[] = [];
  for await (const chunk of stream) parts.push(chunk);
  const text = Buffer.concat(parts).toString();
  const report = JSON.parse(text) as {
    cases: number;
    elapsed_ms: number;
    rows: { case_id: string; status: string }[];
  };
  expect(report.cases).toBe(original.cases.length);
  expect(report.elapsed_ms).toBeGreaterThanOrEqual(0);
  for (const row of report.rows) {
    expect(row.status).toBe(original.results[row.case_id]?.status);
  }
  expect(text).not.toMatch(/"(?:input|body|output|token|payload|restored)"\s*:/);
});

test("evaluation proxy denies unregistered routes, origins and supplied bodies", async ({
  request,
}) => {
  test.skip(mode !== "online");
  const endpoint = "/api/dev/eval/schedule.dst_gap";
  const origin = new URL(test.info().project.use.baseURL as string).origin;
  const crossSite = await request.post(endpoint, { headers: { origin: "https://example.test" } });
  expect(crossSite.status()).toBe(403);
  const unknown = await request.post("/api/dev/eval/schedule.unknown", { headers: { origin } });
  expect(unknown.status()).toBe(404);
  const forbidden = await request.post(endpoint, {
    headers: { origin },
    data: { raw: "DO_NOT_RETURN", route: "/web/replay" },
  });
  expect(forbidden.status()).toBe(400);
  expect(await forbidden.text()).not.toContain("DO_NOT_RETURN");
  const call = await request.post(endpoint + "?extra=ignored", { headers: { origin } });
  expect(call.status()).toBe(403);
});

test("disconnected evaluation console reads the last local report and disables execution", async ({
  page,
}) => {
  test.skip(mode !== "offline");
  await page.goto("/dev/eval");
  await expect(page.getByText(/평가 서버 연결 안 됨.*마지막 보고서 불러옴/)).toBeVisible();
  await expect(page.getByText("python -m evals.serve", { exact: false })).toBeVisible();
  await expect(page.getByRole("button", { name: "전체 보고서 실행" })).toBeDisabled();
  await expect(page.getByRole("button", { name: "schedule.dst_gap 실행" })).toBeDisabled();
  await page.getByRole("button", { name: "cli.claude_normal", exact: true }).click();
  await expect(page.getByText(/python -m pytest tests\/test_corpus_cli_runtime.py/)).toBeVisible();
});

test("disconnected console rejects malformed latest rows without showing values", async ({
  page,
}) => {
  test.skip(mode !== "offline-invalid");
  await page.goto("/dev/eval");
  await expect(page.getByText("마지막 보고서를 읽을 수 없습니다.")).toBeVisible();
  await expect(page.getByRole("button", { name: "전체 보고서 실행" })).toBeDisabled();
  await expect(page.getByRole("button", { name: "schedule.dst_gap", exact: true })).toHaveCount(0);
  await expect(page.locator("body")).not.toContainText("DO_NOT_RETURN_INVALID_REPORT");
});
