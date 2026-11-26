import { randomUUID } from "node:crypto";
import path from "node:path";
import { expect, test } from "@playwright/test";

const fixtures = path.resolve(__dirname, "../../backend/tests/fixtures/documents");

test.beforeEach(async ({ page }) => {
  // This test creates a local user and documents. Run against a disposable database.
  const credentials = {
    email: `document-${randomUUID()}@example.com`,
    password: randomUUID() + "Qa1!",
  };
  expect((await page.request.post("/api/auth/register", { data: credentials })).status()).toBe(201);
  expect((await page.request.post("/api/auth/login", { data: credentials })).ok()).toBeTruthy();
  await page.goto("/chat");
  const cookies = page.getByRole("button", { name: "Reject optional" });
  await cookies.click();
  await page.getByRole("button", { name: "방 작업" }).click();
  await page.getByRole("button", { name: "작업용 채팅방 만들기" }).click();
});

test("a room records a cited HWPX change and downloads the approved Excel copy", async ({
  page,
}) => {
  test.setTimeout(90_000);

  await page.getByLabel("기준 통합문서 업로드").setInputFiles(path.join(fixtures, "master.xlsx"));
  await page.getByLabel("근거 자료 업로드").setInputFiles(path.join(fixtures, "notice.hwpx"));
  await page.getByLabel("시트 이름").fill("Sheet1");
  await page.getByLabel("셀 주소").fill("B4");
  await page.getByRole("button", { name: "근거와 기준값 확인" }).click();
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
  const url = await representative.getByRole("link", { name: "다운로드" }).getAttribute("href");
  const copy = await page.request.get(url!);
  expect(copy.ok()).toBeTruthy();
  expect((await copy.body()).subarray(0, 2).toString()).toBe("PK");
  const runSelector = page.getByRole("combobox", { name: "작업 선택" });
  const originalRun = await runSelector.inputValue();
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
  await expect(page.getByText("사용자 직접 입력", { exact: true })).toBeVisible();
  const approve = page.getByRole("button", { name: "검토한 초안 확정" });
  await expect(approve).toBeDisabled();
  await expect(representative.getByRole("link")).toHaveAttribute("href", url!);
  await page.getByRole("checkbox", { name: /자동 검증되지 않은/ }).check();
  await approve.click();
  await expect(representative.getByRole("link")).not.toHaveAttribute("href", url!);
  const secondFile = await representative.getByRole("link").getAttribute("href");
  await runSelector.selectOption(originalRun);
  await expect(page.getByRole("button", { name: "이 버전 복원" })).toBeDisabled();
  await page.getByRole("checkbox", { name: /새 확정본으로 복원/ }).check();
  await page.getByRole("button", { name: "이 버전 복원" }).click();
  await expect(representative.getByRole("link")).not.toHaveAttribute("href", secondFile!);
  await expect(representative.getByRole("link")).toHaveCount(1);
  const restoredUrl = await representative.getByRole("link").getAttribute("href");
  expect(await (await page.request.get(restoredUrl!)).body()).toEqual(await copy.body());
  await page.reload();
  await page.getByRole("button", { name: "방 작업" }).click();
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
  await expect(page).toHaveURL(/\?id=/);
  await page.reload();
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
  await page.getByRole("button", { name: "New Chat" }).click();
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
  await page.getByRole("tab", { name: "웹 모니터링" }).click();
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
  await expect(page.getByText(/매주 목요일 09:05/)).toBeVisible();
  await page.getByRole("button", { name: "예약 끄기" }).click();
  await expect(page.getByText("예약 꺼짐", { exact: true })).toBeVisible();
  await page
    .getByRole("dialog", { name: "방 작업" })
    .getByRole("button", { name: "Close" })
    .click();
  await page.getByRole("button", { name: "New Chat" }).click();
  await page.getByRole("button", { name: "방 작업", exact: true }).click();
  await expect(page.getByRole("button", { name: "작업용 채팅방 만들기" })).toBeVisible();
});

test("a room saves an explicitly selected alias independently from sending a model request", async ({
  page,
}) => {
  const transmitted: string[] = [];
  page.on("request", (req) => {
    if (req.method() === "POST" && req.url().endsWith("/execute")) transmitted.push(req.url());
  });
  await page.getByRole("tab", { name: "실행 환경" }).click();
  await expect(page.getByLabel("로컬 서버 주소")).toBeVisible();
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
  await page.getByRole("button", { name: "방 작업" }).click();
  await page.getByRole("tab", { name: "실행 환경" }).click();
  await expect(
    page.getByText("한빛테크놀로지 → 한빛테크놀로지(주)", { exact: true }),
  ).toBeVisible();
  await page.getByRole("button", { name: "한빛테크놀로지 별칭 삭제" }).click();
  await expect(page.getByText("한빛테크놀로지 → 한빛테크놀로지(주)", { exact: true })).toHaveCount(
    0,
  );
  expect(transmitted).toEqual([]);
});
