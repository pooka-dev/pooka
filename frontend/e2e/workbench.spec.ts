import { randomUUID } from "node:crypto";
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
  await page.getByRole("button", { name: "방 작업", exact: true }).click();
  await expect(page.getByRole("dialog", { name: "방 작업", exact: true })).toBeVisible();
}

test("a room records a cited HWPX change and downloads the approved Excel copy", async ({
  page,
}) => {
  test.setTimeout(90_000);
  await page.goto("/chat");
  await page.getByRole("button", { name: "선택 쿠키 거부" }).click();

  const entry = page.getByRole("button", { name: "문서 작업 열기", exact: true });
  const footer = page.getByRole("button", { name: "방 작업", exact: true });
  const dialog = page.getByRole("dialog", { name: "방 작업", exact: true });
  const createRoom = dialog.getByRole("button", { name: "작업용 채팅방 만들기" });
  await expect(page.getByRole("textbox", { name: "CLI 입력" })).toBeVisible();
  await entry.press("Enter");
  await expect(createRoom).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  await expect(entry).toBeFocused();
  await footer.click();
  await dialog.getByRole("button", { name: "닫기", exact: true }).click();
  await expect(dialog).toBeHidden();
  await expect(footer).toBeFocused();
  await entry.click();
  await expect(createRoom).toBeVisible();
  const rooms = await page.request.get("/api/conversations");
  expect(rooms.ok()).toBeTruthy();
  expect(await rooms.json()).toMatchObject({ items: [] });
  await createRoom.click();

  await page.getByLabel("기준 통합문서 업로드").setInputFiles(path.join(fixtures, "master.xlsx"));
  await page.getByLabel("근거 자료 업로드").setInputFiles(path.join(fixtures, "notice.hwpx"));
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
  await expect(page.getByTestId("document-review-surface")).toBeVisible();
  await page.getByText(/변경 근거 1개/).click();
  await expect(page.locator("blockquote")).toContainText("15000");
  await page.getByRole("button", { name: "검토한 초안 확정" }).click();
  const representative = page.getByRole("heading", { name: "현재 확정본" }).locator("..");
  await expect(representative).toContainText("master.xlsx");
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
  const runSelector = page.getByRole("combobox", { name: "작업 선택" });
  const originalRun = await runSelector.inputValue();
  const heads = url.replace(/\/[^/]+\/approved-file$/, "?current_only=true");
  const currentRun = async () => (await (await page.request.get(heads)).json())[0]?.id;
  await page.getByRole("button", { name: "근거와 기준값 확인" }).click();
  await page.getByText("기억할 보호 열", { exact: true }).click();
  await expect(page.getByRole("combobox", { name: "보호 유형" })).toHaveValue("AMT");
  await page.getByRole("button", { name: "보호 열 해제" }).click();
  await expect(page.getByRole("button", { name: "보호 열 해제" })).toHaveCount(0);
  await page.getByRole("checkbox", { name: /15000/ }).first().check();
  await page.getByText("변경 값 직접 입력", { exact: true }).click();
  await page.getByLabel("자료형").selectOption("number");
  await page.getByLabel("새 값").fill("16000");
  await page.getByRole("button", { name: "로컬 초안 생성" }).click();
  await page.getByText("변경 값 정정", { exact: true }).click();
  await page.getByLabel("새 값").fill("17000");
  await page.getByRole("button", { name: "정정한 새 초안 저장" }).click();
  await expect(page.locator("dd").filter({ hasText: "17000" })).toBeVisible();
  await expect(page.getByText("사용자 직접 수정", { exact: true })).toBeVisible();
  const approve = page.getByRole("button", { name: "검토한 초안 확정" });
  await expect(approve).toBeDisabled();
  expect(await currentRun()).toBe(originalRun);
  await page.getByRole("checkbox", { name: /자동 검증되지 않은/ }).check();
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
  await runSelector.selectOption(originalRun);
  const restore = page.getByRole("button", { name: "이 버전 복원" });
  await expect(restore).toBeDisabled();
  await page.getByRole("checkbox", { name: /새 확정본으로 복원/ }).check();
  const editSaved = page.waitForResponse((response) =>
    response.url().endsWith("/edits") && response.request().method() === "POST",
  );
  await cellValue.fill("18000");
  await expect(restore).toBeDisabled();
  await page.getByRole("button", { name: "셀 값 적용" }).click();
  await expect(restore).toBeDisabled();
  expect((await editSaved).status()).toBe(201);
  await expect(page.getByText("초안 저장됨", { exact: true })).toBeVisible();
  await runSelector.selectOption(originalRun);
  await page.getByRole("checkbox", { name: /새 확정본으로 복원/ }).check();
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
  await page.getByRole("button", { name: "채팅의 확정본 보기" }).click();
  await expect(dialog.getByRole("link", { name: "사본 저장", exact: true })).toHaveAttribute("href", restoredUrl);
  await page.reload();
  await page.getByRole("button", { name: "방 작업", exact: true }).click();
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
  await page.getByRole("button", { name: /실행기 설정 Codex · 보통/ }).click();
  await expect(page.getByRole("combobox", { name: "실행기", exact: true })).toHaveValue("codex");
  const preferences = page.waitForResponse(
    (response) =>
      response.url().endsWith("/cli-preferences") && response.request().method() === "PUT",
  );
  await page.getByLabel("노력 수준").selectOption("high");
  await page.keyboard.press("Escape");
  const savedPreferences = await preferences;
  expect(savedPreferences.ok()).toBeTruthy();
  expect(await savedPreferences.json()).toEqual({ engine: "codex", effort: "high" });
  await page.reload();
  await expect(page.getByRole("button", { name: /실행기 설정 Codex · 높음/ })).toBeVisible();
  await page.getByLabel("CLI 입력").fill("합성 질문");
  await expect(page.getByRole("button", { name: "최근 대화 최대 1턴 포함" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  expect(requests).toHaveLength(0);
  await page.getByRole("button", { name: "Codex로 보내기" }).click();
  await expect(page.getByText("합성 답변", { exact: true })).toBeVisible();
  expect(requests).toEqual([
    {
      engine: "codex",
      effort: "high",
      include_recent: true,
      recent_limit: 1,
      text: "합성 질문",
      allow_external: true,
      protected: false,
    },
  ]);

  // Sending the first message creates a durable room and preserves the active stream.
  await page.getByRole("button", { name: "새 대화" }).click();
  await expect(page).not.toHaveURL(/\?id=/);
  await page.getByLabel("CLI 입력").fill("새 방 첫 질문");
  await expect(page.getByRole("button", { name: /실행기 설정 Codex · 보통/ })).toBeVisible();
  await page.getByRole("button", { name: "Codex로 보내기" }).click();
  await expect(page).toHaveURL(/\?id=/);
  await expect(page.getByText("합성 답변", { exact: true })).toBeVisible();
  expect(requests[1]).toEqual({
    engine: "codex",
    effort: "medium",
    include_recent: false,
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
  await openWorkbench(page);
  await page.getByRole("tab", { name: "예약", exact: true }).click();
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
  await page
    .getByRole("dialog", { name: "방 작업", exact: true })
    .getByRole("button", { name: "닫기" })
    .click();
  await page.getByRole("button", { name: "새 대화" }).click();
  await page.getByRole("button", { name: "방 작업", exact: true }).click();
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
  await expect(page.getByRole("link", { name: "기기 실행 환경 설정 열기" })).toHaveAttribute("href", "/settings/runtime");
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
  await page.getByRole("button", { name: "방 작업", exact: true }).click();
  await page.getByRole("tab", { name: "실행 환경" }).click();
  await expect(
    page.getByText("한빛테크놀로지 → 한빛테크놀로지(주)", { exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "한빛테크놀로지 별칭 삭제" }).click();
  await expect(page.getByText("한빛테크놀로지 → 한빛테크놀로지(주)", { exact: true })).toHaveCount(
    0,
  );
  expect(transmitted).toEqual([]);
  await page.getByRole("link", { name: "기기 실행 환경 설정 열기" }).click();
  await expect(page).toHaveURL(/\/settings\/runtime$/);
  await expect(page.getByRole("heading", { name: "실행 환경 점검" })).toBeVisible();
  await expect(page.getByLabel("로컬 서버 주소")).toBeVisible();
  await expect(page.getByText("사용량 확인", { exact: true })).toBeVisible();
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
  await expect(page.getByRole("dialog", { name: "방 작업", exact: true })).toBeHidden();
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
  await openWorkbench(page);
  await page.getByText("파일 가명 사본과 복원", { exact: true }).click();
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
  const download = page.getByRole("button", { name: "가명 사본 저장" });
  if (!response.ok()) {
    expect(response.status()).toBe(400);
    await expect(page.getByText(/검증된 한국어 개인정보 탐지기를 활성화/)).toBeVisible();
    await expect(download).toHaveCount(0);
    return;
  }
  const copy = Buffer.from((await response.json()).data, "base64").toString("utf-8");
  expect(copy).toContain("FILE_PII_");
  expect(copy).not.toContain("010-0000-9876");
  await expect(download).toBeVisible();
  const saved = page.waitForEvent("download");
  await download.click();
  expect((await saved).suggestedFilename()).toBe("가명-사본.txt");
});

test("a chat reservation stays local and posts one reminder in its room", async ({ page }) => {
  await openSavedRoom(page);
  await expect(page.getByRole("dialog", { name: "방 작업", exact: true })).toHaveCount(0);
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

  await page.getByRole("button", { name: "방 작업", exact: true }).click();
  await page.getByRole("tab", { name: "예약", exact: true }).click();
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
  const work = page.getByRole("dialog", { name: "방 작업", exact: true });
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
    await page.getByRole("button", { name: "방 작업", exact: true }).click();
    await work.getByRole("tab", { name: "예약", exact: true }).click();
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
  await expect(page.getByRole("dialog", { name: "방 작업", exact: true })).toHaveCount(0);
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
  await expect(proposal.getByLabel("업무")).toHaveValue("web");
  expect(writes.filter((path) => /\/(cli-chat|proposals|confirm)$/.test(path))).toHaveLength(0);
});

test("chat waits for the startup schedule check before showing its composer", async ({ page }) => {
  await openSavedRoom(page);
  let resume!: () => void;
  const held = new Promise<void>((resolve) => { resume = resolve; });
  await page.route("**/api/workbench/schedules/missed", async (route) => {
    await held;
    await route.continue();
  });
  try {
    await page.reload({ waitUntil: "domcontentloaded" });
    await expect(page.getByText("놓친 예약을 확인하고 있습니다…")).toBeVisible();
    await expect(page.getByRole("textbox", { name: "CLI 입력" })).toHaveCount(0);
  } finally {
    resume();
  }
  await expect(page.getByRole("textbox", { name: "CLI 입력" })).toBeVisible();
});

test("missed schedules open before chat and allow postponing or skipping", async ({ page }) => {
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
  const review = page.getByRole("region", { name: "예약", exact: true });
  await expect(review.getByRole("heading", { name: "예약", exact: true })).toBeFocused();
  await expect(page.locator('[title="New Chat"]')).toHaveCount(0);
  await expect(review).toContainText("예약을 만든 방 · 2회");
  await expect(page.getByRole("dialog", { name: "놓친 예약" })).toHaveCount(0);
  await expect(page.getByRole("textbox", { name: "CLI 입력" })).toHaveCount(0);
  await page.keyboard.press("Tab");
  await expect(review.getByRole("button", { name: "지금 한 번 실행" })).toBeFocused();
  await review.getByRole("button", { name: "나중에 확인" }).click();
  expect(page.url()).toBe(originalUrl);
  await expect(page.getByRole("heading", { name: "문서 작업" })).toBeFocused();
  await expect(page.getByRole("textbox", { name: "CLI 입력" })).toBeVisible();
  expect(skipRequests).toBe(0);

  await page.getByLabel("CLI 입력").fill("합성 질문");
  const running = page.waitForRequest((request) =>
    request.method() === "POST" && request.url().endsWith("/cli-chat"),
  );
  await page.getByRole("button", { name: "Codex로 보내기" }).click();
  await running;

  const reopen = page.getByRole("button", { name: "놓친 예약", exact: true });
  const dialog = page.getByRole("dialog", { name: "놓친 예약", exact: true });
  await reopen.click();
  await dialog.getByRole("button", { name: "채팅방 열기", exact: true }).click();
  await expect(page.getByText("이 채팅을 나가면 실행 연결이 종료됩니다.")).toBeVisible();
  expect(page.url()).toBe(originalUrl);
  await page.getByRole("button", { name: "이 방에 머물기" }).click();
  completeStream();
  await expect(page.getByRole("button", { name: "Codex로 보내기" })).toBeVisible();

  await reopen.click();
  await dialog.getByRole("button", { name: "채팅방 열기", exact: true }).click();
  await expect(page).toHaveURL(new RegExp(`\\?id=${room.id}$`));
  await expect(page.getByRole("heading", { name: "예약을 만든 방" })).toBeVisible();
  await reopen.click();
  await dialog.getByRole("button", { name: "건너뛰기" }).click();
  await expect(dialog).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "예약을 만든 방" })).toBeFocused();
  expect(skipRequests).toBe(1);
});

test("an unavailable schedule check can be deferred without losing chat and local work", async ({ page }) => {
  await page.route("**/api/workbench/schedules/missed", (route) =>
    route.fulfill({ status: 503, json: { detail: "Synthetic schedule failure" } }));
  await page.goto("/chat");
  await page.getByRole("button", { name: "선택 쿠키 거부" }).click();
  await page.getByRole("button", { name: "채팅 먼저 열기" }).click();
  await expect(page.getByRole("textbox", { name: "CLI 입력" })).toBeVisible();
  await expect(page.getByRole("button", { name: "예약 조회 다시 하기" })).toBeVisible();
  await openWorkbench(page);
  await expect(page.getByRole("button", { name: "작업용 채팅방 만들기" })).toBeVisible();
});

test("a user edits an existing Excel cell and approves it without a source file", async ({ page }, testInfo) => {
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
  await expect(page.getByText("사용자 직접 수정", { exact: true })).toBeVisible();
  await page.screenshot({ path: testInfo.outputPath("workbook-review.png"), fullPage: true });
  const downloads = await page.getByRole("link", { name: "저장된 편집 사본 받기" }).all();
  const draft = await page.request.get((await downloads[0]!.getAttribute("href"))!);
  expect(draft.ok()).toBeTruthy();
  expect(draft.headers()["content-type"]).toContain("spreadsheetml");
  await page.getByRole("button", { name: "검토한 초안 확정" }).click();
  await expect(page.getByText("현재 확정본", { exact: true })).toBeVisible();
  await page.getByText("셀 주소로 읽고 편집", { exact: true }).click();
  await page.getByPlaceholder("B4").filter({ visible: true }).first().fill("B4");
  await expect(page.getByLabel("셀 값", { exact: true })).toHaveValue("15000");

});
