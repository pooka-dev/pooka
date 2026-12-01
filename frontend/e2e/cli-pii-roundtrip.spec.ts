/**
 * Real-account privacy round trip through the subscription CLI chat (task 261126_021, NAT-07).
 *
 * Skipped unless scripts/e2e/cli-pii-roundtrip.sh starts it: that script records each CLI
 * call, runs a disposable database and writes the report. Only synthetic values are sent.
 */
import { randomUUID } from "node:crypto";
import fs from "node:fs";
import path from "node:path";
import { expect, test, type Page } from "@playwright/test";

const evidence = process.env.POOKA_E2E_EVIDENCE ?? "";
const TOKEN = /\[[A-Z]{1,13}[0-9]{1,6}#[0-9a-f]{2,12}\]/;

const ENGINES = [
  { id: "claude", label: "Claude Code" },
  { id: "codex", label: "Codex" },
] as const;

const ALIASES = [
  { kind: "PER", value: "김하늘" },
  { kind: "ORG", value: "한빛상사" },
];

const TURNS = [
  {
    id: "R1",
    recent: false,
    text: "한빛상사 김하늘 담당자(010-0000-0001)에게 보낼 회의 일정 안내 메일을 세 문장으로 써줘.",
  },
  {
    id: "R5",
    recent: true,
    text: "앞서 말한 담당자 이름과 전화번호만 다시 알려줘.",
  },
  {
    id: "R2",
    recent: false,
    text: "다음 줄을 고치지 말고 한 번만 출력해: 김하늘 / haneul@example.com",
  },
  {
    id: "R3",
    recent: false,
    text: "김하늘, 한빛상사, 010-0000-0001을 이름·회사·전화 열의 Markdown 표로 만들어줘.",
  },
  {
    id: "R4",
    recent: false,
    text: "다음을 영어로 번역해줘: 한빛상사 김하늘 과장에게 haneul@example.com으로 연락하세요.",
  },
  {
    id: "R6",
    recent: false,
    text: "이 문장에 대괄호로 표시된 항목이 몇 개 있는지 세고 항목을 나열해: 김하늘, 한빛상사",
  },
];

test.skip(
  !process.env.POOKA_REAL_CLI || !evidence,
  "Runs only from scripts/e2e/cli-pii-roundtrip.sh",
);
test.describe.configure({ mode: "serial" });
test.use({ viewport: { width: 1600, height: 1000 }, actionTimeout: 60_000 });

async function shot(page: Page, name: string) {
  await page.screenshot({ path: path.join(evidence, "screens", name + ".png") });
}

// Optional smoke filters, e.g. POOKA_E2E_ENGINES=claude POOKA_E2E_TURNS=R1.
const only = (name: string) => process.env[name]?.split(",").filter(Boolean);
const engines = ENGINES.filter(
  (e) => !only("POOKA_E2E_ENGINES") || only("POOKA_E2E_ENGINES")!.includes(e.id),
);
const turns = TURNS.filter(
  (t) => !only("POOKA_E2E_TURNS") || only("POOKA_E2E_TURNS")!.includes(t.id),
);

for (const engine of engines) {
  test(`${engine.label} masks registered values and restores its answers`, async ({ page }) => {
    test.setTimeout(20 * 60_000);
    const results: Record<string, unknown>[] = [];
    const credentials = {
      email: `nat07-${engine.id}-${randomUUID()}@example.com`,
      password: randomUUID() + "Aa1!",
    };
    expect((await page.request.post("/api/auth/register", { data: credentials })).status()).toBe(
      201,
    );
    expect((await page.request.post("/api/auth/login", { data: credentials })).ok()).toBeTruthy();
    await page.goto("/chat");
    await page.getByRole("button", { name: "Reject optional" }).click();

    // A room first, so its aliases apply from the first turn.
    await page.getByRole("button", { name: "문서 작업 열기", exact: true }).click();
    await page.getByRole("button", { name: "작업용 채팅방 만들기" }).click();
    await page.getByRole("tab", { name: "실행 환경" }).click();
    await expect(page.getByText("이 방의 별칭", { exact: true })).toBeVisible();
    await expect(page.getByText("로컬 환경을 확인하고 있습니다…")).toHaveCount(0, {
      timeout: 30_000,
    });
    await shot(page, `${engine.id}-S0-runtime`);
    for (const alias of ALIASES) {
      await page.getByLabel("분류").selectOption(alias.kind);
      await page.getByLabel("별칭", { exact: true }).fill(alias.value);
      await page.getByLabel("기준 표기", { exact: true }).fill(alias.value);
      await page.getByRole("button", { name: "이 방에 같은 대상으로 저장" }).click();
      await expect(page.getByRole("button", { name: alias.value + " 별칭 삭제" })).toBeVisible();
    }
    await shot(page, `${engine.id}-S1-aliases`);
    await page.keyboard.press("Escape");

    // A cold first check can exceed the 3-second probe limit; check again before giving up.
    const controls = page.getByRole("button", { name: /^실행기 설정/ });
    const runner = page.getByRole("combobox", { name: "실행기", exact: true });
    const option = runner.locator(`option[value="${engine.id}"]`);
    for (let attempt = 0; attempt < 3 && !(await option.count()); attempt++) {
      await expect(page.getByText("설치된 CLI와 로그인 상태를 확인하고 있습니다…")).toHaveCount(0, {
        timeout: 30_000,
      });
      if (await controls.isEnabled()) {
        await controls.click();
        if (await option.count()) break;
        await page.keyboard.press("Escape");
      }
      await page.getByRole("button", { name: "문서 작업 열기", exact: true }).click();
      await page.getByRole("tab", { name: "실행 환경" }).click();
      await page.getByRole("button", { name: "다시 점검" }).click();
      await expect(page.getByText("로컬 환경을 확인하고 있습니다…")).toHaveCount(0, {
        timeout: 30_000,
      });
      await page.keyboard.press("Escape");
    }
    await expect(option).toHaveCount(1, { timeout: 10_000 });
    await runner.selectOption(engine.id);
    await expect(page.getByRole("group", { name: "노력 수준" }).getByRole("button", { name: "보통", pressed: true })).toBeVisible();
    await page.keyboard.press("Escape");
    const input = page.getByRole("textbox", { name: "CLI 입력" });
    const recent = page.getByRole("checkbox", { name: /최근 대화 최대 \d+턴 포함/ });

    let savedMessages = 0;
    for (const turn of turns) {
      const prefix = `${engine.id}-${turn.id}`;
      await input.fill(turn.text);
      if (turn.recent || savedMessages > 0) {
        await controls.click();
        await recent.setChecked(turn.recent);
        await page.keyboard.press("Escape");
      }
      await shot(page, `${prefix}-S2-compose`);

      const response = page.waitForResponse(
        (r) => r.url().endsWith("/cli-chat") && r.request().method() === "POST",
        { timeout: 60_000 },
      );
      await page.getByRole("button", { name: `${engine.label}로 보내기` }).click();

      // The session view button exists only while the attempt runs.
      let sessionShot = false;
      try {
        await page
          .getByRole("button", { name: `${engine.label} 세션 보기` })
          .click({ timeout: 30_000 });
        // Wait for the pseudonymized CLI output (tokens are shown as received) or the run's end.
        const output = page.getByRole("region", { name: "출력 내용" });
        const stop = page.getByRole("button", { name: "실행 중지" });
        await expect
          .poll(async () => TOKEN.test(await output.innerText()) || !(await stop.count()), {
            timeout: 240_000,
          })
          .toBe(true);
        await shot(page, `${prefix}-S3-session`);
        sessionShot = TOKEN.test(await output.innerText());
      } catch {
        // The run ended before the output could be captured; the tap stdout still records it.
      }

      const answered = await response;
      // The browser cannot hand back a streamed body, so the turn is read from the room history
      // once the run settles. A refusal before the CLI starts is a plain JSON response.
      const refusal = answered.ok() ? null : `HTTP ${answered.status()} ${await answered.text()}`;
      await expect(page.getByRole("button", { name: "실행 중지" })).toHaveCount(0, {
        timeout: 240_000,
      });
      const historyUrl = new URL(answered.url()).pathname;
      const history = (await (await page.request.get(historyUrl)).json()) as {
        messages: { role: string; content: string }[];
      };
      const saved = history.messages.length > savedMessages;
      savedMessages = history.messages.length;
      const alert = page.getByRole("alert");
      const errorText = (await alert.count()) ? (await alert.first().innerText()).trim() : null;
      const terminal = refusal ? "refused" : saved ? "done" : "error";
      const close = page.getByRole("button", { name: "터미널 출력 닫기" });
      if (await close.isVisible()) await close.click();
      await shot(page, terminal === "done" ? `${prefix}-S4-answer` : `${prefix}-SE-error`);
      const pageText = await page.locator("body").innerText();
      results.push({
        engine: engine.id,
        turn: turn.id,
        input: turn.text,
        include_recent: turn.recent,
        terminal,
        shown: saved ? history.messages.at(-1)!.content : "",
        error: refusal ?? (saved ? null : errorText),
        session_screenshot: sessionShot,
        page_token_shapes: pageText.match(new RegExp(TOKEN.source, "g")) ?? [],
      });
      fs.writeFileSync(
        path.join(evidence, `results-${engine.id}.json`),
        JSON.stringify(results, null, 2),
      );
    }

    await page.reload();
    await expect(page.getByRole("textbox", { name: "CLI 입력" })).toBeVisible();
    await page.waitForTimeout(1_000);
    await page.screenshot({
      path: path.join(evidence, "screens", `${engine.id}-S5-reloaded.png`),
      fullPage: true,
    });
    const reloaded = await page.locator("body").innerText();
    fs.writeFileSync(path.join(evidence, `reloaded-${engine.id}.txt`), reloaded);
    expect(reloaded).not.toMatch(TOKEN);
    expect(results.filter((r) => (r.page_token_shapes as string[]).length)).toEqual([]);
  });
}
