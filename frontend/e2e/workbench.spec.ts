import { randomUUID } from "node:crypto";
import { copyFile, mkdir, readFile } from "node:fs/promises";
import path from "node:path";
import { expect, test, type Page } from "@playwright/test";

const fixtures = path.resolve(__dirname, "../../backend/tests/fixtures/documents");

test.beforeEach(async ({ page, baseURL }) => {
  await page.context().addCookies([{ name: "pooka_locale", value: "ko", url: baseURL! }]);
  // This test creates a local user and documents. Run against a disposable database.
  const credentials = {
    email: `document-${randomUUID()}@example.com`,
    password: randomUUID() + "Qa1!",
  };
  expect((await page.request.post("/api/auth/register", { data: credentials })).status()).toBe(201);
  expect((await page.request.post("/api/auth/login", { data: credentials })).ok()).toBeTruthy();
});

async function openSavedRoom(page: Page) {
  const response = await page.request.post("/api/conversations", { data: { title: "문서 작업" } });
  expect(response.ok()).toBeTruthy();
  const room = await response.json();
  await page.goto("/chat?id=" + room.id);
  await page.getByRole("button", { name: "선택 쿠키 거부" }).click();
  await expect(page.getByRole("heading", { name: "문서 작업", exact: true })).toBeVisible({ timeout: 20_000 });
  return room.id as string;
}

async function openWorkbench(page: Page) {
  await page.getByRole("button", { name: "문서 작업 열기", exact: true }).click();
  await expect(page.getByRole("complementary", { name: "문서 작업", exact: true })).toBeVisible();
}

async function openSchedules(page: Page) {
  const schedules = page.getByRole("button", { name: "예약", exact: true });
  if (!(await schedules.isVisible())) {
    await page.locator("[data-room-list-opener]").filter({ visible: true }).click();
  }
  await schedules.click();
  await expect(page.getByRole("region", { name: "예약 작업", exact: true })).toBeVisible();
}

test("a room records a cited HWPX change and downloads the approved Excel copy", async ({
  page,
}) => {
  test.setTimeout(90_000);
  await page.goto("/chat");
  await page.getByRole("button", { name: "선택 쿠키 거부" }).click();

  const entry = page.getByRole("button", { name: "문서 작업 열기", exact: true });
  const dialog = page.getByRole("complementary", { name: "문서 작업", exact: true });
  const createRoom = dialog.getByRole("button", { name: "작업용 채팅방 만들기" });
  await entry.click();
  await expect(createRoom).toBeVisible();
  const rooms = await page.request.get("/api/conversations");
  expect(rooms.ok()).toBeTruthy();
  expect(await rooms.json()).toMatchObject({ items: [] });
  await createRoom.click();

  await page.getByLabel("기준 통합문서 업로드").setInputFiles(path.join(fixtures, "master.xlsx"));
  await dialog.getByRole("button", { name: "근거 선택 계속" }).click();
  await page.getByLabel("근거 자료 업로드").setInputFiles(path.join(fixtures, "notice.hwpx"));
  await dialog.getByRole("button", { name: "보호 확인 계속" }).click();
  await dialog.getByRole("button", { name: "변경할 셀 선택" }).click();
  await page.getByLabel("시트 이름").fill("Sheet1");
  await page.getByLabel("셀 주소", { exact: true }).fill("B4");
  await page.getByText("식별 열 연결", { exact: true }).click();
  await page.getByLabel("근거 자료의 식별 열 이름").fill("거래처");
  await page.getByRole("button", { name: "연결할 행 추가" }).click();
  await page.getByLabel("식별 셀 주소", { exact: true }).fill("A4");
  await page.getByLabel("현재 셀 값").fill("가상거래처");
  await page.getByLabel("근거의 식별 값").fill("가상거래처");
  const createdRun = page.waitForResponse(
    (response) =>
      response.url().endsWith("/documents/runs") && response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "근거와 기준값 확인" }).click();
  expect((await (await createdRun).json()).targets[0].row_key).toBe("가상거래처");
  await page.getByText("기억할 보호 열", { exact: true }).click();
  await expect(page.getByText(/확인된 머리글.*3행 견적액/)).toBeVisible();
  await page.getByRole("combobox", { name: "보호 유형" }).selectOption("AMT");
  await page.getByRole("button", { name: "이 방에서 보호 열 기억" }).click();
  await expect(page.getByRole("button", { name: "보호 열 해제" })).toBeVisible();
  await page.getByRole("checkbox", { name: /15000/ }).first().check();
  await page.getByText("변경 값 직접 입력", { exact: true }).click();
  await page.getByLabel("자료형").selectOption("number");
  await page.getByLabel("새 값").fill("15000");
  await page.getByRole("button", { name: "로컬 초안 생성" }).click();
  await expect(page.getByText("현재 확정본", { exact: true })).toHaveCount(0);
  // The room's status widget in the chat offers the same action; review from the document pane.
  const review = dialog.getByRole("button", { name: "변경안 검토" });
  const changes = page.getByRole("region", { name: "변경 선택" });
  let approvalRequests = 0;
  page.on("request", (request) => {
    if (request.method() === "POST" && new URL(request.url()).pathname.endsWith("/approve")) {
      approvalRequests++;
    }
  });
  await review.click();
  const cancel = changes.getByRole("button", { name: "취소", exact: true });
  await expect(changes.getByRole("heading", { name: "변경 선택" })).toBeFocused();
  await changes.getByText(/변경 근거 1개/).click();
  await expect(changes.locator("blockquote")).toContainText("15000");
  await cancel.click();
  await expect(review).toBeFocused();
  expect(approvalRequests).toBe(0);
  await review.click();
  const confirm = changes.getByRole("button", { name: "확인", exact: true });
  await page.route("**/approve", (route) =>
    route.fulfill({ status: 409, json: { detail: "Version conflict" } }), { times: 1 });
  await confirm.click();
  await expect(changes.getByRole("alert")).toBeVisible();
  expect(approvalRequests).toBe(1);
  await expect(page.getByText("현재 확정본", { exact: true })).toHaveCount(0);
  await changes.getByRole("button", { name: "최신 상태 확인" }).click();
  await confirm.click();
  const representative = page.getByRole("heading", { name: "현재 확정본" }).locator("..");
  await expect(representative).toContainText("master.xlsx");
  await expect(dialog.getByRole("heading", { name: "확정", exact: true })).toBeFocused();
  expect(approvalRequests).toBe(2);
  const currentCopyLink = async (expected?: string) => {
    const view = representative.getByRole("button", { name: "확정본 보기" });
    const save = dialog.getByRole("link", { name: "사본 저장", exact: true });
    if (expected) {
      await expect.poll(async () => {
        await view.click();
        return await save.getAttribute("href");
      }).toContain(expected);
    } else await view.click();
    return (await save.getAttribute("href"))!;
  };
  const url = await currentCopyLink();
  const copy = await page.request.get(url!);
  expect(copy.ok()).toBeTruthy();
  expect((await copy.body()).subarray(0, 2).toString()).toBe("PK");
  const runSelector = page.getByRole("button", { name: "작업 선택" });
  const runDetails = page.locator("#selected-document-version");
  const originalRun = (await runDetails.getAttribute("data-document-run"))!;
  const selectRun = async (runId: string) => {
    await runSelector.click();
    await page.getByRole("menuitem").and(page.locator(`[data-document-run="${runId}"]`)).click();
  };
  const heads = url.replace(/\/[^/]+\/approved-file$/, "?current_only=true");
  const currentRun = async () => (await (await page.request.get(heads)).json())[0]?.id;
  const steps = dialog.getByRole("navigation", { name: "문서 작업 단계" });
  await page.getByRole("button", { name: "새 변경안 준비", exact: true }).click();
  await steps.getByRole("button", { name: "변경안", exact: true }).click();
  await page.getByRole("button", { name: "근거와 기준값 확인" }).click();
  await page.getByText("기억할 보호 열", { exact: true }).click();
  await expect(page.getByRole("combobox", { name: "보호 유형" })).toHaveValue("AMT");
  await page.getByRole("button", { name: "보호 열 해제" }).click();
  const removal = page.getByRole("region", { name: "보호 열 규칙을 해제할까요?" });
  await removal.getByRole("button", { name: "해제 확인" }).click();
  await expect(removal).toHaveCount(0);
  await expect(page.getByRole("button", { name: "보호 열 해제" })).toHaveCount(0);
  await page.getByRole("checkbox", { name: /15000/ }).first().check();
  await page.getByText("변경 값 직접 입력", { exact: true }).click();
  await page.getByLabel("자료형").selectOption("number");
  await page.getByLabel("새 값").fill("16000");
  await page.getByRole("button", { name: "로컬 초안 생성" }).click();
  await page.getByText("변경 값 정정", { exact: true }).click();
  await page.getByLabel("새 값").fill("17000");
  const correction = page.waitForResponse(
    (response) => response.url().endsWith("/correct") && response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "정정한 새 초안 저장" }).click();
  const corrected = await correction;
  expect(corrected.status()).toBe(201);
  await expect(runDetails).toHaveAttribute("data-document-run", (await corrected.json()).id);
  await review.click();
  await expect(changes.locator("dd").filter({ hasText: "17000" })).toBeVisible();
  await expect(changes.getByText("사용자 직접 수정", { exact: true })).toBeVisible();
  const approve = changes.getByRole("button", { name: "확인", exact: true });
  const verified = changes.getByRole("checkbox", { name: /자동 검증되지 않은/ });
  await expect(approve).toBeDisabled();
  expect(await currentRun()).toBe(originalRun);
  await verified.check();
  await steps.getByRole("button", { name: "변경안", exact: true }).click();
  await expect(changes).toHaveCount(0);
  await steps.getByRole("button", { name: "기준 문서", exact: true }).click();
  await steps.getByRole("button", { name: "변경안", exact: true }).click();
  await review.click();
  await expect(changes.locator("dd").filter({ hasText: "17000" })).toBeVisible();
  await expect(verified).not.toBeChecked();
  await expect(approve).toBeDisabled();
  await verified.check();
  await approve.click();
  await expect.poll(currentRun).not.toBe(originalRun);
  const secondRun = await currentRun();
  const secondFile = await currentCopyLink(secondRun);
  expect(secondFile).not.toBe(url);
  await representative.getByRole("button", { name: "장부 편집" }).click();
  const cellValue = page.getByLabel("셀 값", { exact: true });
  async function openCellValue() {
    await page.getByText("셀 주소로 읽고 편집", { exact: true }).click();
    await page.getByPlaceholder("B4").filter({ visible: true }).first().fill("B4");
  }
  await openCellValue();
  await expect(cellValue).toHaveValue("17000");
  await selectRun(originalRun);
  const restore = page.getByRole("button", { name: "이 버전 복원" });
  const compare = page.getByRole("button", { name: "복원할 변경 비교" });
  await compare.click();
  await expect(page.getByRole("heading", { name: "현재 확정본과 복원할 버전" })).toBeVisible();
  await expect(restore).toBeEnabled();
  const editSaved = page.waitForResponse((response) =>
    response.url().endsWith("/edits") && response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "취소", exact: true }).click();
  await cellValue.fill("18000");
  await expect(compare).toBeDisabled();
  await page.getByRole("button", { name: "셀 값 적용" }).click();
  await expect(compare).toBeDisabled();
  expect((await editSaved).status()).toBe(201);
  await expect(page.getByText("초안 저장됨", { exact: true })).toBeVisible();
  await selectRun(originalRun);
  if (await compare.isVisible()) await compare.click();
  await expect(page.getByText(/복원하면 저장된 편집 초안/)).toBeVisible();
  let finishRestore = () => {};
  const blockedRestore = new Promise<void>((resolve) => { finishRestore = resolve; });
  await page.route("**/restore", async (route) => {
    await blockedRestore;
    await route.continue();
  }, { times: 1 });
  await restore.click();
  try {
    await expect(cellValue).toBeDisabled();
  } finally {
    finishRestore();
  }
  await expect.poll(currentRun).not.toBe(secondRun);
  await expect(cellValue).toHaveCount(0);
  await openCellValue();
  await expect(cellValue).toHaveValue("15000");
  const restoredUrl = await currentCopyLink(await currentRun());
  expect(restoredUrl).not.toBe(secondFile);
  expect(await (await page.request.get(restoredUrl!)).body()).toEqual(await copy.body());
  await page.keyboard.press("Escape");
  await page.locator('[data-status-widget="document"]').getByRole("button", { name: "확정본 열기" }).click();
  await expect(dialog.getByRole("link", { name: "사본 저장", exact: true })).toHaveAttribute("href", restoredUrl);
  await page.reload();
  await page.getByRole("button", { name: "문서 작업 열기", exact: true }).click();
  await expect(page.getByRole("heading", { name: "현재 확정본" })).toBeVisible();
});

test("an explicit CLI send forwards the selected context and keeps the room choice", async ({
  page,
}) => {
  const requests: unknown[] = [];
  // Intercept before dispatch so the test never contacts a subscription or runs a local CLI.
  await page.route("**/api/workbench/runtime/doctor", (route) =>
    route.fulfill({
      json: {
        runtimes: [
          {
            id: "codex",
            label: "Codex CLI",
            available: true,
            installed: true,
            protected: false,
            auth: "configured",
            location: "external",
            model: null,
            detail: "",
            install_url: null,
          },
        ],
        priorities: { chat: ["codex"], document: [], web: [] },
      },
    }),
  );
  await page.route("**/cli-chat", async (route) => {
    if (route.request().method() === "GET") {
      const history = await route.fetch();
      expect(history.ok()).toBeTruthy();
      return route.fulfill({
        response: history,
        json: {
          ...(await history.json()),
          messages: [
            { role: "user", content: "기존 기록" },
            { role: "assistant", content: "이전 답변" },
          ],
        },
      });
    }
    requests.push(route.request().postDataJSON());
    return route.fulfill({
      contentType: "application/x-ndjson",
      body: [{ type: "start" }, { type: "text", text: "합성 답변" }, { type: "done" }]
        .map((o) => JSON.stringify(o))
        .join("\n"),
    });
  });
  await openSavedRoom(page);
  await expect(page.getByText("이전 답변", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: /실행기 설정 Codex.* · 보통/ }).click();
  await expect(page.getByRole("combobox", { name: "실행기", exact: true })).toHaveValue("codex");
  const preferences = page.waitForResponse(
    (response) =>
      response.url().endsWith("/cli-preferences") && response.request().method() === "PUT",
  );
  await page.getByRole("group", { name: "노력 수준" }).getByRole("button", { name: "높음", exact: true }).click();
  await page.keyboard.press("Escape");
  const savedPreferences = await preferences;
  expect(savedPreferences.ok()).toBeTruthy();
  expect(await savedPreferences.json()).toEqual({ engine: "codex", effort: "high", model: "default" });
  await page.reload();
  await page.getByRole("button", { name: /실행기 설정 Codex.* · 높음.*최근 대화 포함/ }).click();
  await page.getByRole("checkbox", { name: "최근 대화 최대 1턴 포함" }).uncheck();
  await page.keyboard.press("Escape");
  await page.getByLabel("CLI 입력").fill("합성 질문");
  expect(requests).toHaveLength(0);
  await page.getByRole("button", { name: "Codex로 보내기" }).click();
  await expect(page.getByText("합성 답변", { exact: true })).toBeVisible();
  expect(requests).toEqual([
    {
      engine: "codex",
      effort: "high",
      include_recent: false,
      permission_level: 3,
      text: "합성 질문",
      allow_external: true,
      protected: false,
    },
  ]);

  // Sending the first message creates a durable room and preserves the active stream.
  await page.getByRole("button", { name: "새 대화" }).click();
  await expect(page).not.toHaveURL(/\?id=/);
  await page.getByLabel("CLI 입력").fill("새 방 첫 질문");
  await expect(page.getByRole("button", { name: /실행기 설정 Codex.* · 보통/ })).toBeVisible();
  await page.getByRole("button", { name: "Codex로 보내기" }).click();
  await expect(page).toHaveURL(/\?id=/);
  await expect(page.getByText("합성 답변", { exact: true })).toBeVisible();
  expect(requests[1]).toEqual({
    engine: "codex",
    effort: "medium",
    include_recent: false,
    permission_level: 3,
    text: "새 방 첫 질문",
    allow_external: true,
    protected: false,
  });
  expect(requests).toHaveLength(2);
});

test("a YAML schedule stays editable and a new chat leaves a document-only room", async ({
  page,
}) => {
  await openSavedRoom(page);
  await openSchedules(page);
  await page.getByRole("button", { name: "페이지 등록" }).click();
  await page.getByText("YAML 설정 가져오기", { exact: true }).click();
  await page
    .getByLabel("예약 YAML")
    .fill(
      "Task:\n  name: 합성 포털\n  url: https://example.org/notices\n  selector: main\n  skill: ego-browser\nSkill:\n  name: ego-browser\nTrigger:\n  task: 합성 포털\n  interval_minutes: 525600\n  timezone: Asia/Seoul",
    );
  await page.getByRole("button", { name: "설정 미리보기" }).click();
  await expect(page.getByLabel("페이지 이름", { exact: true })).toHaveValue("합성 포털");
  await page.getByLabel("실행 방식").selectOption("weekly");
  await page.getByRole("combobox", { name: "요일", exact: true }).selectOption("3");
  await page.getByLabel("실행 시각").fill("09:05");
  await page.getByText("내 페이지 목록", { exact: true }).click();
  await page.getByRole("button", { name: "새 페이지 저장" }).click();
  await expect(page.getByRole("option", { name: "합성 포털" })).toHaveCount(1);
  await page.getByRole("button", { name: "예약 추가", exact: true }).click();
  await page.getByRole("button", { name: "예약 확정", exact: true }).click();
  await expect(page.getByText(/매주 목요일 09:05/)).toBeVisible();
  await page.getByRole("button", { name: "예약 끄기" }).click();
  await expect(page.getByText("예약 꺼짐", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "새 대화" }).click();
  await openWorkbench(page);
  await expect(page.getByRole("button", { name: "작업용 채팅방 만들기" })).toBeVisible();
});

test("a room saves an explicitly selected alias independently from sending a model request", async ({
  page,
}) => {
  await openSavedRoom(page);
  await openWorkbench(page);
  const transmitted: string[] = [];
  page.on("request", (req) => {
    if (req.method() === "POST" && req.url().endsWith("/execute")) transmitted.push(req.url());
  });
  await page.getByRole("tab", { name: "실행 환경" }).click();
  await expect(page.getByRole("button", { name: "기기 실행 환경 설정 열기" })).toBeVisible();
  await expect(page.getByLabel("로컬 서버 주소")).toHaveCount(0);
  await page.getByLabel("별칭", { exact: true }).fill("한빛테크놀로지");
  await page.getByText("유사한 기준 표기 찾기", { exact: true }).click();
  await page.getByLabel("기준표 후보 (한 줄에 한 개)").fill("한빛테크놀로지(주)\n부산물류");
  await page.getByRole("button", { name: "로컬에서 후보 비교" }).click();
  await page.getByRole("button", { name: "기준으로 선택" }).first().click();
  await expect(page.getByLabel("기준 표기", { exact: true })).toHaveValue("한빛테크놀로지(주)");
  await page.getByRole("button", { name: "이 방에 같은 대상으로 저장" }).click();
  await expect(
    page.getByText("한빛테크놀로지 → 한빛테크놀로지(주)", { exact: true }),
  ).toBeVisible();
  await page.reload();
  await page.getByRole("button", { name: "문서 작업 열기", exact: true }).click();
  await page.getByRole("tab", { name: "실행 환경" }).click();
  await expect(
    page.getByText("한빛테크놀로지 → 한빛테크놀로지(주)", { exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "한빛테크놀로지 별칭 삭제" }).click();
  await expect(page.getByText("한빛테크놀로지 → 한빛테크놀로지(주)", { exact: true })).toHaveCount(
    0,
  );
  expect(transmitted).toEqual([]);
  const roomUrl = page.url();
  await page.getByRole("button", { name: "기기 실행 환경 설정 열기" }).click();
  await expect(page.getByRole("dialog", { name: "설정" })).toBeVisible();
  await expect(page).toHaveURL(/[?&]settings=runners/);
  await expect(page.getByRole("heading", { name: "실행 환경 점검" })).toBeVisible();
  await expect(page.getByLabel("로컬 서버 주소")).toBeVisible();
  await expect(page.getByText("사용량 확인", { exact: true })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog", { name: "설정" })).toHaveCount(0);
  await expect(page).toHaveURL(roomUrl);
});

test("a long CLI draft shows protected ranges and sends only the confirmed selection", async ({
  page,
}) => {
  await page.route("**/api/workbench/runtime/doctor", (route) =>
    route.fulfill({
      json: {
        runtimes: [
          {
            id: "claude",
            label: "Claude Code",
            available: true,
            installed: true,
            protected: false,
            auth: "configured",
            location: "external",
            model: null,
            detail: "",
            install_url: null,
          },
        ],
        priorities: { chat: ["claude"], document: [], web: [] },
      },
    }),
  );
  const sends: { text: string; selection: { fragment: number } }[] = [];
  await page.route("**/cli-chat", async (route) => {
    if (route.request().method() === "GET") return route.continue();
    sends.push(route.request().postDataJSON());
    return route.fulfill({
      contentType: "application/x-ndjson",
      body: [
        { type: "start" },
        { type: "text", text: "선택한 요청을 받았습니다." },
        { type: "done" },
      ]
        .map((frame) => JSON.stringify(frame))
        .join("\n"),
    });
  });

  await openSavedRoom(page);
  await expect(page.getByRole("complementary", { name: "문서 작업", exact: true })).toBeHidden();
  const prefix = "읽을 본문\n" + "a".repeat(11_980) + "\n";
  const selected = "전화 010-0000-1234\n두 번째 자료";
  const input = page.getByRole("textbox", { name: "CLI 입력" });
  await input.fill(prefix + selected);
  const checked = page.waitForResponse((r) => r.url().endsWith("/cli-input-plan"));
  await page.getByRole("button", { name: "Claude Code로 보내기", exact: true }).click();
  const checkedResponse = await checked;
  expect(checkedResponse.ok()).toBeTruthy();
  const plan = (await checkedResponse.json()) as {
    fragments: { start: number; end: number; preview: string }[];
  };
  const fragment = plan.fragments.at(-1)!;
  const source = Array.from(prefix + selected);
  const exactSelection = source.slice(fragment.start, fragment.end).join("");
  const ranges = page.getByRole("group", { name: "보낼 범위 확인" });
  await expect(ranges).toBeVisible();
  expect(sends).toHaveLength(0);
  await ranges
    .getByRole("button", { name: /~[\d,]+자/ })
    .last()
    .click();
  const preview = page.getByLabel("선택 범위의 가명 미리보기");
  await expect(preview).not.toContainText("010-0000-1234");
  await expect(preview).toContainText(/\[T1#[0-9a-f]+\]/);
  await ranges.getByRole("button", { name: "이 범위를 Claude Code로 보내기" }).click();
  await expect(page.getByText("선택한 요청을 받았습니다.")).toBeVisible();
  expect(sends).toHaveLength(1);
  expect(sends[0]?.selection.fragment).toBe(1);
  expect(sends[0]?.text).toBe(exactSelection);
  expect(sends[0]?.text).not.toContain("읽을 본문");
  await expect(input).toHaveValue(/^읽을 본문/);
});

test("file pseudonym controls either reject an unavailable detector or offer a masked copy", async ({
  page,
}) => {
  await openSavedRoom(page);
  const input = page.getByRole("textbox", { name: "CLI 입력" });
  await input.fill("작성 중인 초안");
  await page.getByRole("button", { name: "파일 보호" }).click();
  await expect(page.getByRole("complementary", { name: "문서 작업", exact: true })).toHaveCount(0);
  await page.getByLabel("원본 또는 돌아온 사본").setInputFiles({
    name: "synthetic.txt",
    mimeType: "text/plain",
    buffer: Buffer.from("가상 연락처 010-0000-9876\r\n"),
  });
  const protectedRequest = page.waitForResponse(
    (response) =>
      response.url().endsWith("/file-pseudonyms") && response.request().method() === "POST",
  );
  await page.getByRole("button", { name: "가명 사본 만들기" }).click();
  const response = await protectedRequest;
  await expect(input).toHaveValue("작성 중인 초안");
  const download = page.getByRole("button", { name: "가명 사본 저장" });
  if (!response.ok()) {
    expect(response.status()).toBe(400);
    await expect(page.getByText(/검증된 한국어 개인정보 탐지기를 활성화/)).toBeVisible();
    await expect(download).toHaveCount(0);
    return;
  }
  const copy = Buffer.from((await response.json()).data, "base64").toString("utf-8");
  expect(copy).toMatch(/\[\[veilkit:[a-f0-9]{32}:1\]\]/);
  expect(copy).not.toContain("010-0000-9876");
  await expect(download).toBeVisible();
  const saved = page.waitForEvent("download");
  await download.click();
  expect((await saved).suggestedFilename()).toBe("가명-사본.txt");
});

test("a chat reservation stays local and posts one reminder in its room", async ({ page }) => {
  await openSavedRoom(page);
  await expect(page.getByRole("complementary", { name: "문서 작업", exact: true })).toHaveCount(0);
  const outbound: string[] = [];
  page.on("request", (request) => {
    if (request.method() === "POST" && request.url().endsWith("/cli-chat"))
      outbound.push(request.url());
  });
  await page.getByLabel("CLI 입력").fill("매일 오전 9시에 알려줘");
  await page.getByRole("button", { name: "예약 제안 보기" }).click();
  const proposal = page.getByRole("region", { name: "예약 제안" });
  await expect(proposal).toBeVisible();
  await proposal.getByLabel("예약 이름").fill("매일 자료 확인");
  await proposal.getByLabel("알림 내용").fill("자료를 검토하세요.");
  await expect(proposal.getByLabel("업무")).toHaveValue("reminder");
  await expect(proposal.getByLabel("시각")).toHaveValue("09:00");
  await proposal.getByRole("button", { name: "예약 미리보기" }).click();
  await expect(proposal.getByRole("heading", { name: "예약 내용 확인" })).toBeVisible();
  await proposal.getByRole("button", { name: "예약 확정" }).click();
  await expect(
    page.getByRole("status").filter({ hasText: "POOKA에 예약을 등록했습니다." }),
  ).toBeVisible();
  expect(outbound).toEqual([]);

  await openSchedules(page);
  const rule = page
    .locator("section")
    .filter({ has: page.getByRole("heading", { name: "매일 자료 확인" }) });
  await rule.getByRole("button", { name: "지금 확인", exact: true }).click();
  await expect(rule.getByText("알림 게시", { exact: true })).toBeVisible({ timeout: 15_000 });
  await rule.getByRole("button", { name: "실행 기록", exact: true }).click();
  await expect(rule.getByText("자료를 검토하세요.", { exact: true })).toBeVisible();
});

test("a weekly checklist keeps separate progress and one local message for every run", async ({
  page,
}) => {
  test.setTimeout(75_000);
  const room = await openSavedRoom(page);
  let laterTurnAt: string | null = null;
  await page.route(`**/runtime/rooms/${room}/cli-chat`, async (route) => {
    if (route.request().method() !== "GET") return route.abort();
    const response = await route.fetch();
    expect(response.ok()).toBeTruthy();
    return route.fulfill({
      response,
      json: {
        ...(await response.json()),
        messages: [
          { role: "user", content: "지난 회의의 인계 사항", started_at: "2020-01-02T01:00:00Z" },
          {
            role: "assistant",
            content: "인계 내용을 정리했습니다.",
            started_at: "2020-01-02T01:00:00Z",
          },
          ...(laterTurnAt
            ? [
                { role: "user", content: "마감 후 결과 확인", started_at: laterTurnAt },
                {
                  role: "assistant",
                  content: "다음 업무를 준비했습니다.",
                  started_at: laterTurnAt,
                },
              ]
            : []),
        ],
      },
    });
  });
  await page.reload();
  const transcript = page.getByLabel("채팅 메시지");
  await expect(transcript.getByText("인계 내용을 정리했습니다.", { exact: true })).toBeVisible();
  const labels = ["남은 업무 확인", "마감 자료 보관", "담당자에게 인계"];
  const writes: string[] = [];
  page.on("request", (request) => {
    if (request.method() === "POST") writes.push(new URL(request.url()).pathname);
  });
  await page.getByLabel("CLI 입력").fill("매주 금요일 4시에 이 방에 마감 체크리스트를 올려 줘.");
  await page.getByRole("button", { name: "예약 제안 보기" }).click();
  const proposal = page.getByRole("region", { name: "예약 제안" });
  await expect(proposal.getByLabel("업무")).toHaveValue("checklist");
  await proposal.getByLabel("예약 이름").fill("주간 마감 확인");
  await proposal.getByLabel("체크리스트 항목", { exact: true }).fill(labels.join("\n"));
  await proposal.getByRole("button", { name: "예약 미리보기" }).click();
  for (const item of labels) await expect(proposal.getByText(item, { exact: true })).toBeVisible();
  await expect(proposal).toContainText("매주 금요일");
  await expect(proposal).toContainText("다음 실행 예상");
  const stamp = await proposal.locator("time").getAttribute("datetime");
  expect(Date.parse(stamp ?? "")).toBeGreaterThan(Date.now());
  expect(writes.filter((path) => path.endsWith("/confirm"))).toHaveLength(0);
  await proposal.getByRole("button", { name: "예약 확정" }).click();
  await expect(
    page.getByRole("status").filter({ hasText: "POOKA에 예약을 등록했습니다." }),
  ).toBeVisible();

  await expect(page.getByLabel("CLI 입력")).toHaveValue("");
  const work = page.getByRole("region", { name: "예약 작업", exact: true });
  const rule = work
    .locator("section")
    .filter({ has: page.getByRole("heading", { name: "주간 마감 확인" }) });
  const firstItem = rule.getByRole("checkbox", { name: labels[0], exact: true });
  const messages = async () => {
    const response = await page.request.get(`/api/conversations/${room}/messages`);
    expect(response.ok()).toBeTruthy();
    return (await response.json()).items.map((message: { content: string }) => message.content);
  };
  async function openHistory() {
    await openSchedules(page);
    await rule.getByRole("button", { name: "실행 기록", exact: true }).click();
  }
  await openHistory();
  await rule.getByRole("button", { name: "지금 확인", exact: true }).click();
  await expect(firstItem).toHaveCount(1, { timeout: 15_000 });
  for (const label of labels)
    await expect(rule.getByRole("checkbox", { name: label })).not.toBeChecked();
  await expect(rule.getByText("모델 호출 없음", { exact: false }).first()).toBeVisible();
  const firstPosted = await messages();
  expect(firstPosted).toHaveLength(1);
  for (const label of labels) expect(firstPosted[0]).toContain(label);

  const saved = page.waitForResponse(
    (response) =>
      response.request().method() === "PATCH" && response.url().endsWith("/checklist/0"),
  );
  await firstItem.focus();
  await firstItem.press("Space");
  expect((await saved).ok()).toBeTruthy();
  await page.keyboard.press("Escape");
  await expect(work).toHaveCount(0);
  const title = transcript.getByText("주간 마감 확인", { exact: true });
  await expect(title).toHaveCount(1, { timeout: 15_000 });
  await expect(transcript.getByText("인계 내용을 정리했습니다.", { exact: true })).toBeVisible();
  const visibleText = await transcript.innerText();
  expect(visibleText.indexOf("주간 마감 확인")).toBeGreaterThan(
    visibleText.indexOf("인계 내용을 정리했습니다."),
  );
  const postedItems = transcript.getByRole("listitem");
  await expect(postedItems).toHaveText(labels);
  laterTurnAt = new Date().toISOString();
  await page.reload();
  await expect(title).toHaveCount(1);
  await expect(transcript.getByText("다음 업무를 준비했습니다.", { exact: true })).toBeVisible();
  const reopenedText = await transcript.innerText();
  expect(reopenedText.indexOf("인계 내용을 정리했습니다.")).toBeLessThan(
    reopenedText.indexOf("주간 마감 확인"),
  );
  expect(reopenedText.indexOf("주간 마감 확인")).toBeLessThan(
    reopenedText.indexOf("다음 업무를 준비했습니다."),
  );
  await openHistory();
  await expect(firstItem).toBeChecked();
  await rule.getByRole("button", { name: "지금 확인", exact: true }).click();
  await expect(firstItem).toHaveCount(2, { timeout: 15_000 });
  for (const label of labels)
    await expect(rule.getByRole("checkbox", { name: label }).first()).not.toBeChecked();
  await expect(firstItem.last()).toBeChecked();
  const both = await messages();
  expect(both).toHaveLength(2);
  for (const message of both) for (const label of labels) expect(message).toContain(label);
  expect(writes.filter((path) => path.endsWith("/confirm"))).toHaveLength(1);
  expect(writes.filter((path) => path.endsWith("/cli-chat"))).toHaveLength(0);
});

test("a one-time request stays in the composer and recurring web checks still select a URL", async ({
  page,
}) => {
  await openSavedRoom(page);
  const writes: string[] = [];
  page.on("request", (request) => {
    if (request.method() === "POST") writes.push(new URL(request.url()).pathname);
  });
  await expect(page.getByRole("complementary", { name: "문서 작업", exact: true })).toHaveCount(0);
  // Keep a protocol mismatch from dispatching a real CLI during this regression.
  await page.route("**/cli-chat", (route) =>
    route.request().method() === "POST" ? route.abort() : route.continue(),
  );
  const input = page.getByLabel("CLI 입력");
  const oneTimeRequests = [
    "내일 아침 9시에 알려줘",
    "내일 아침 9시에 알림 예약해줘",
    "내일 9시에 한 번만 알려줘",
  ];
  for (const text of oneTimeRequests) {
    await input.fill(text);
    const detected = page.waitForResponse(
      (response) =>
        response.url().endsWith("/schedule-detection") && response.request().method() === "POST",
    );
    await page.getByRole("button", { name: "예약 제안 보기", exact: true }).click();
    expect((await (await detected).json()).status).toBe("unsupported_once");
    await expect(page.getByText(/일회성 예약은 등록되지 않았습니다/)).toBeVisible();
    await expect(input).toHaveValue(text);
  }
  const proposal = page.getByRole("region", { name: "예약 제안" });
  await expect(proposal).toHaveCount(0);
  await input.fill("1분마다 고정 알림을 예약해");
  await page.getByRole("button", { name: "예약 제안 보기" }).click();
  await expect(proposal.getByLabel("업무")).toHaveValue("reminder");
  await expect(proposal.getByLabel("분 간격", { exact: true })).toHaveValue("1");
  await proposal.getByRole("button", { name: "취소", exact: true }).click();
  await expect(input).toHaveValue("1분마다 고정 알림을 예약해");
  await input.fill("매일 오전 9시에 알람 설정해줘");
  await page.getByRole("button", { name: "예약 제안 보기" }).click();
  await expect(proposal.getByLabel("업무")).toHaveValue("reminder");
  await expect(proposal.getByLabel("시각")).toHaveValue("09:00");
  await proposal.getByRole("button", { name: "취소", exact: true }).click();
  await input.fill("매일 오전 9시에 https://example.com/notice 확인해 줘");
  await page.getByRole("button", { name: "예약 제안 보기" }).click();
  // A web task adds the browser choice, whose "Chrome 업무 프로필" option also matches "업무".
  await expect(proposal.getByLabel(/^업무/)).toHaveValue("web");
  expect(writes.filter((path) => /\/(cli-chat|proposals|confirm)$/.test(path))).toHaveLength(0);
});

test("chat stays usable during the startup schedule check", async ({ page }) => {
  await openSavedRoom(page);
  let resume!: () => void;
  let requested!: () => void;
  const held = new Promise<void>((resolve) => { resume = resolve; });
  const received = new Promise<void>((resolve) => { requested = resolve; });
  await page.route("**/api/workbench/schedules/missed", async (route) => {
    requested();
    await held;
    await route.continue();
  });
  await page.route((url) => url.pathname === "/api/conversations" && url.searchParams.has("limit"), async (route) => {
    await held;
    await route.continue();
  });
  const input = page.getByRole("textbox", { name: "CLI 입력" });
  try {
    await page.reload({ waitUntil: "domcontentloaded" });
    await received;
    await input.fill("예약 조회 중 작성한 초안");
    await expect(page.getByRole("dialog")).toHaveCount(0);
  } finally {
    resume();
  }
  await expect(input).toHaveValue("예약 조회 중 작성한 초안");
});

test("missed schedules open beside chat and allow postponing or skipping", async ({ page }) => {
  test.setTimeout(60_000);
  await page.setViewportSize({ width: 720, height: 520 });
  await openSavedRoom(page);
  const roomResponse = await page.request.post("/api/conversations", {
    data: { title: "예약을 만든 방" },
  });
  expect(roomResponse.ok()).toBeTruthy();
  const room = await roomResponse.json();
  const originalUrl = page.url();
  const ruleId = randomUUID();
  let pending = true;
  let skipRequests = 0;
  const schedule = {
    room_id: room.id,
    rule_id: ruleId,
    room_title: "예약을 만든 방",
    rule_name: "아침 확인",
    missed_count: 2,
    first_due: "2026-11-23T00:00:00Z",
    definition_revision: "0".repeat(64),
    can_run: true,
    timezone: "Asia/Seoul",
  };
  await page.route("**/api/workbench/schedules/missed", (route) =>
    route.fulfill({ json: pending ? [schedule] : [] }),
  );
  await page.route(`**/monitors/${ruleId}/skip`, (route) => {
    skipRequests += 1;
    pending = false;
    return route.fulfill({ json: {} });
  });

  await page.route("**/api/workbench/runtime/doctor", (route) =>
    route.fulfill({
      json: {
        runtimes: [{ id: "codex", label: "Codex CLI", available: true, installed: true }],
        priorities: { chat: ["codex"], document: [], web: [] },
      },
    }),
  );
  let completeStream!: () => void;
  const waitForCompletion = new Promise<void>((resolve) => { completeStream = resolve; });
  await page.route("**/cli-chat", async (route) => {
    if (route.request().method() === "GET") return route.continue();
    await waitForCompletion;
    return route.fulfill({ contentType: "application/x-ndjson", body: '{"type":"done"}\n' });
  });

  await page.reload();
  const review = page.getByRole("complementary", { name: "놓친 예약", exact: true });
  await expect(review).toContainText("예약을 만든 방 · 2회");
  await expect(page.getByRole("dialog", { name: "놓친 예약" })).toHaveCount(0);
  await expect(page.getByRole("textbox", { name: "CLI 입력" })).toBeVisible();
  await review.getByRole("button", { name: "나중에 확인" }).click();
  expect(page.url()).toBe(originalUrl);
  await expect(review).toBeHidden();
  await expect(page.getByRole("textbox", { name: "CLI 입력" })).toBeVisible();
  expect(skipRequests).toBe(0);

  await page.getByLabel("CLI 입력").fill("합성 질문");
  const running = page.waitForRequest((request) =>
    request.method() === "POST" && request.url().endsWith("/cli-chat"),
  );
  await page.getByRole("button", { name: "Codex로 보내기" }).click();
  await running;

  await openSchedules(page);
  const reopen = page.getByRole("button", { name: "놓친 예약", exact: true });
  const dialog = page.getByRole("complementary", { name: "놓친 예약", exact: true });
  await reopen.click();
  await dialog.getByRole("button", { name: "채팅방 열기", exact: true }).click();
  await expect(page.getByText("이 채팅을 나가면 실행 연결이 종료됩니다.")).toBeVisible();
  expect(page.url()).toBe(originalUrl);
  await page.getByRole("button", { name: "이 방에 머물기" }).click();
  completeStream();
  await page.getByRole("button", { name: "뒤로 가기" }).click();
  await expect(page.getByRole("button", { name: "Codex로 보내기" })).toBeVisible();

  await openSchedules(page);
  await reopen.click();
  await dialog.getByRole("button", { name: "채팅방 열기", exact: true }).click();
  await expect(page).toHaveURL(new RegExp(`\\?id=${room.id}$`));
  await expect(page.getByRole("heading", { name: "예약을 만든 방" })).toBeVisible();
  await openSchedules(page);
  await reopen.click();
  await dialog.getByRole("button", { name: "건너뛰기" }).click();
  await expect(dialog).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "예약 작업" })).toBeVisible();
  expect(skipRequests).toBe(1);
});

test("an unavailable schedule check keeps chat and local work available", async ({ page }) => {
  await page.route("**/api/workbench/schedules/missed", (route) =>
    route.fulfill({ status: 503, json: { detail: "Synthetic schedule failure" } }));
  await page.goto("/chat");
  await page.getByRole("button", { name: "선택 쿠키 거부" }).click();
  await expect(page.getByRole("textbox", { name: "CLI 입력" })).toBeVisible();
  await openSchedules(page);
  await expect(page.getByRole("button", { name: "예약 조회 다시 하기" })).toBeVisible();
  await page.getByRole("button", { name: "뒤로 가기" }).click();
  await openWorkbench(page);
  await expect(page.getByRole("button", { name: "작업용 채팅방 만들기" })).toBeVisible();
});

test("a user edits an existing Excel cell and approves it without a source file", async ({ page }) => {
  test.setTimeout(90_000);
  const room = await openSavedRoom(page);
  await openWorkbench(page);
  await page.getByLabel("기준 통합문서 업로드").setInputFiles(path.join(fixtures, "master.xlsx"));
  await page.getByRole("button", { name: "장부 편집", exact: true }).click();

  const grid = page.getByTestId("workbook-grid");
  await expect(grid).toBeVisible();
  const canvases = grid.locator("canvas");
  let sheet: Awaited<ReturnType<typeof canvases.boundingBox>> = null;
  await expect.poll(async () => {
    for (const canvas of await canvases.all()) {
      const rect = await canvas.boundingBox();
      if (rect && rect.width > 250 && rect.height > 270) {
        sheet = rect;
        return true;
      }
    }
    return false;
  }).toBe(true);
  await page.mouse.click(sheet!.x + 164, sheet!.y + 102);
  await page.keyboard.type("15000");
  await page.keyboard.press("Enter");

  const edited = page.waitForResponse((response) =>
    response.url().includes(`/conversations/${room}/documents/workbooks/`) &&
    response.url().endsWith("/edits") && response.request().method() === "POST",
  );
  const response = await edited;
  expect(response.status(), await response.text()).toBe(201);
  const copy = await response.json();
  expect(copy.changes).toMatchObject([{ origin: "user", evidence_refs: [], value: 15000 }]);
  expect(copy.targets).toMatchObject([{ cell: "B4", expected_value: 12000 }]);
  const downloads = await page.getByRole("link", { name: "저장된 편집 사본 받기" }).all();
  const draft = await page.request.get((await downloads[0]!.getAttribute("href"))!);
  expect(draft.ok()).toBeTruthy();
  expect(draft.headers()["content-type"]).toContain("spreadsheetml");
  await page.getByRole("complementary", { name: "문서 작업", exact: true })
    .getByRole("button", { name: "변경안 검토" }).click();
  const changes = page.getByRole("region", { name: "변경 선택" });
  await expect(changes.getByText("사용자 직접 수정", { exact: true })).toBeVisible();
  await changes.getByRole("button", { name: "확인", exact: true }).click();
  await expect(page.getByText("현재 확정본", { exact: true })).toBeVisible();
  await page.getByText("셀 주소로 읽고 편집", { exact: true }).click();
  await page.getByPlaceholder("B4").filter({ visible: true }).first().fill("B4");
  await expect(page.getByLabel("셀 값", { exact: true })).toHaveValue("15000");

});

test("an agent workbook opens beside the chat and the edited copy survives reload", async ({ page }) => {
  test.setTimeout(60_000);
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.route("**/api/workbench/runtime/doctor", (route) => route.fulfill({ json: {
    runtimes: [{ id: "claude", label: "Claude Code", location: "external", available: true }],
    priorities: { chat: ["claude"], document: [], web: [] },
  } }));
  const room = await openSavedRoom(page);
  const basic = "https://a2ui.org/specification/v1_0/catalogs/basic/catalog.json";
  const office = "https://agent-kit.local/catalogs/office/v1/catalog.json";
  const message = {
    id: randomUUID(), conversation_id: room, role: "assistant", content: "합성 장부를 준비했습니다.",
    created_at: new Date().toISOString(),
    tool_calls: [{
      tool_call_id: "artifact", tool_name: "show_document", args: {}, status: "completed",
      result: { a2ui: [{
        version: "1.0",
        createSurface: {
          surfaceId: "workbook", catalogId: basic, components: [
            { id: "root", component: "Column", children: ["book"] },
            { id: "book", component: "OfficeDocument", "@catalogId": office, file: "agent.xlsx", title: "견적 장부" },
          ],
        },
      }] },
    }],
  };
  await page.route("**/api/conversations/" + room + "/messages", (route) => route.fulfill({
    json: { items: [message], total: 1 },
  }));
  const workbookPath = "**/api/conversations/" + room + "/workspace/agent.xlsx";
  const isolatedWorkspace = process.env.POOKA_E2E_WORKSPACE_DIR;
  if (isolatedWorkspace) {
    const directory = path.join(isolatedWorkspace, room);
    await mkdir(directory, { recursive: true });
    await copyFile(path.join(fixtures, "master.xlsx"), path.join(directory, "agent.xlsx"));
  } else {
    const uploaded = await page.request.post("/api/files/upload", {
      multipart: { file: {
        name: "agent.xlsx",
        mimeType: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        buffer: await readFile(path.join(fixtures, "master.xlsx")),
      } },
    });
    expect(uploaded.status()).toBe(201);
    const { id } = await uploaded.json();
    await page.route("**/documents/workspace-workbook", (route) => route.fulfill({ json: { id } }));
  }
  await page.route(workbookPath + "/preview", (route) => route.fulfill({
    contentType: "text/html; charset=utf-8", body: "<!doctype html><p>합성 장부 미리보기</p>",
  }));

  await page.reload();
  const card = page.getByTestId("office-document");
  const panel = page.getByRole("complementary", { name: "견적 장부" });
  await expect(card.locator("iframe")).toHaveCount(0);
  await card.click();
  await expect(panel).toBeVisible();
  await expect(panel.frameLocator("iframe").getByText("합성 장부 미리보기")).toBeVisible();
  await expect(panel.getByRole("link", { name: "원본 다운로드" })).toBeVisible();
  await expect(page.getByRole("region", { name: "에이전트 대화" })).toBeVisible();

  await page.setViewportSize({ width: 390, height: 770 });
  await expect(page.getByRole("complementary", { name: "견적 장부" })).toBeVisible();
  await page.setViewportSize({ width: 1440, height: 900 });
  await panel.getByRole("button", { name: "편집", exact: true }).click();
  await expect(panel.getByTestId("workbook-grid").getByText("Sheet1", { exact: true })).toBeVisible();
  await panel.getByText("셀 주소로 읽고 편집", { exact: true }).click();
  await panel.getByLabel("셀 주소").fill("B4");
  const value = panel.getByLabel("셀 값");
  await expect(value).toHaveValue("12000");
  await value.fill("15000");
  const collapse = page.getByRole("button", { name: "대화 사이드바 축소" });
  const expand = page.getByRole("button", { name: "대화 사이드바 확장" });
  await collapse.click();
  await expect(value).toHaveValue("15000");
  await expand.click();
  await expect(collapse).toBeFocused();
  const schedule = page.getByRole("button", { name: "예약", exact: true });
  await schedule.press("Enter");
  const discard = page.getByRole("dialog", { name: "저장하지 않은 입력이 있습니다." });
  await expect(discard).toBeVisible();
  await page.keyboard.press("ControlOrMeta+b");
  await expect(discard).toBeVisible();
  await discard.getByRole("button", { name: "계속 수정" }).press("Enter");
  await expect(panel.getByRole("heading", { name: "견적 장부" })).toBeFocused();
  await expect(value).toHaveValue("15000");

  const saved = page.waitForResponse((response) => response.url().endsWith("/edits")
    && response.request().method() === "POST");
  await panel.getByRole("button", { name: "셀 값 적용" }).click();
  await panel.getByRole("button", { name: "편집 사본 저장" }).click();
  const response = await saved;
  expect(response.status()).toBe(201);
  const copy = await response.json();
  const download = panel.getByRole("link", { name: "편집 사본 다운로드" });
  const uri = await download.getAttribute("href");
  expect(uri).toContain(copy.id);

  const reopenOrigin = process.env.POOKA_E2E_REOPEN_URL;
  if (reopenOrigin) await page.goto(new URL("/chat?id=" + room, reopenOrigin).href);
  else await page.reload();
  await card.click();
  await panel.getByRole("button", { name: "편집", exact: true }).click();
  await expect(download).toHaveAttribute("href", uri!);
  await panel.getByRole("button", { name: "미리보기 닫기" }).click();
  await expect(card).toBeFocused();
});

test("the room registers a notice, resumes its held occurrence and accepts one workbook change", async ({
  page,
}) => {
  test.setTimeout(100_000);
  const room = await openSavedRoom(page);
  await openSchedules(page);
  const { exerciseEffectiveNotice } = await import("./effective-notice.mjs");
  await exerciseEffectiveNotice(page, room);
});

test("a correction attached during review takes the user back to the same blocked occurrence", async ({
  page,
}) => {
  test.setTimeout(100_000);
  const room = await openSavedRoom(page);
  await openSchedules(page);
  const { exerciseEffectiveNotice } = await import("./effective-notice.mjs");
  await exerciseEffectiveNotice(page, room, async (step, review) => {
    if (step !== "notice-review") return;
    const uploaded = await page.evaluate(async (roomId) => {
      const form = new FormData();
      form.append("schedule_room", roomId);
      form.append(
        "file",
        new File(
          [
            "출처 합성 포털\n거래처 합성 공급\n개정 R3\n게시일 2021-01-01\n효력 기간 2021-01-01 ~ 종료일 없음\nT-17 단가 17,000원",
          ],
          "new-notice.txt",
          { type: "text/plain" },
        ),
      );
      return (await fetch("/api/files/upload", { method: "POST", body: form })).status;
    }, room);
    expect(uploaded).toBe(201);
    const stale = page.waitForResponse(
      (r) => r.url().endsWith("/approve") && r.request().method() === "POST",
    );
    await review.getByRole("button", { name: "확인", exact: true }).click();
    expect((await stale).status()).toBe(409);
    await expect(review.getByRole("button", { name: "확인", exact: true })).toBeDisabled();
    await review.getByRole("button", { name: "원래 회차 열기" }).click();
    await expect(page.getByRole("heading", { name: "선택한 회차" })).toBeVisible();
    await page.getByText("공지 등록 관리", { exact: true }).click();
    await page.getByRole("combobox", { name: /^new-notice\.txt/ }).selectOption("remove");
    await page.getByRole("button", { name: "등록 변경 확인" }).click();
    await page.getByRole("button", { name: "공지 등록 변경 확정" }).click();
    await expect(page.getByRole("button", { name: "공지 등록 변경 확정" })).toHaveCount(0);
    await page.getByRole("button", { name: "이 회차 다시 준비" }).click();
    await page.getByRole("button", { name: "문서 변경 내역 열기" }).click();
    await page.getByRole("complementary", { name: "문서 작업", exact: true })
      .getByRole("button", { name: "변경안 검토" }).click();
    await expect(review.getByText("예약 공지", { exact: true })).toBeVisible();
  });
});
