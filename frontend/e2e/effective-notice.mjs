import path from "node:path";
import { fileURLToPath } from "node:url";
import { readFile } from "node:fs/promises";
import { expect } from "@playwright/test";
const fixtures = fileURLToPath(new URL("../../backend/tests/fixtures/documents/", import.meta.url));

/** @param {import("@playwright/test").Page} page
 * @param {string} room
 * @param {(name:string, locator:import("@playwright/test").Locator)=>Promise<void>} capture */
export async function exerciseEffectiveNotice(page, room, capture = async () => {}) {
  await page.getByRole("button", { name: "새 예약 제안" }).click();
  await page.getByLabel("예약 이름").fill("합성 단가 회차");
  await page.getByLabel(/^업무/).selectOption("modify");
  await page.getByLabel("예약 메모").fill("T-17 단가 검토");
  await page.getByLabel("값 선택 방식").selectOption("notice");
  await page.getByLabel("이 방에 예약 자료 첨부").setInputFiles({
    name: "master.xlsx",
    mimeType: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    buffer: await readFile(path.join(fixtures, "master.xlsx")),
  });
  await page.getByLabel("대상 XLSX").selectOption({ label: "master.xlsx" });
  await page.getByLabel("공지 출처").fill("합성 포털");
  await page.getByLabel("거래처", { exact: true }).fill("합성 공급");
  await page.getByLabel("공지 항목").fill("T-17");
  await page.getByLabel("시트", { exact: true }).fill("Sheet1");
  await page.getByLabel("셀", { exact: true }).fill("B4");
  await page.getByLabel("반복 방식").selectOption("interval");
  await page.getByRole("button", { name: "예약 미리보기" }).click();
  await expect(page.getByText("T-17 → Sheet1!B4")).toBeVisible();
  const created = page.waitForResponse(
    (r) => r.request().method() === "POST" && r.url().endsWith("/confirm"),
  );
  await page.getByRole("button", { name: "예약 확정" }).click();
  const rule = await (await created).json();
  await page.getByRole("button", { name: "지금 확인" }).click();
  await page.getByRole("button", { name: "실행 기록" }).click();
  await expect(page.getByText("기준일에 적용할 공지를 등록하세요.")).toBeVisible({
    timeout: 20_000,
  });
  await capture("notice-held", page.getByRole("region", { name: "회차 공지 근거" }));
  const originalRun = await page.getByText(/업무 기준일 · /).textContent();
  await page.getByText("공지 등록 관리", { exact: true }).click();
  await page.getByLabel("이 방에 예약 자료 첨부").setInputFiles({
    name: "local-r2.txt",
    mimeType: "text/plain",
    buffer: Buffer.from(
      "출처 합성 포털\n거래처 합성 공급\n개정 R2\n게시일 2020-01-01\n효력 기간 2020-01-01 ~ 종료일 없음\nT-17 단가 15,000원",
    ),
  });
  await page.getByRole("combobox", { name: /^local-r2\.txt/ }).selectOption("add");
  await page.getByLabel("이 방에 예약 자료 첨부").setInputFiles({
    name: "oversized.txt",
    mimeType: "text/plain",
    buffer: Buffer.alloc(5 * 1024 * 1024, 65),
  });
  await expect(page.getByRole("combobox", { name: /^oversized\.txt/ })).toBeVisible();
  await page.getByRole("button", { name: "등록 변경 확인" }).click();
  await expect(page.getByRole("heading", { name: "등록 변경 확인" })).toBeFocused();
  await page.getByRole("button", { name: "공지 등록 변경 확정" }).click();
  await expect(page.getByRole("button", { name: "공지 등록 변경 확정" })).toHaveCount(0);
  await page.getByRole("button", { name: "이 회차 다시 준비" }).click();
  const noticeEvidence = page.getByRole("region", { name: "회차 공지 근거" });
  await expect(noticeEvidence.getByRole("link", { name: "oversized.txt" })).toBeVisible();
  await noticeEvidence.getByRole("button", { name: "이 예약에서 제외" }).click();
  const exclude = page.getByRole("dialog", { name: "이 예약에서 제외할까요?" });
  await expect(exclude.getByText(/다시 등록할 때까지 같은 내용/)).toBeVisible();
  await expect(exclude.getByRole("button", { name: "취소" })).toBeFocused();
  await exclude.getByRole("button", { name: "제외하고 이 회차 다시 준비" }).click();
  await expect(exclude).toHaveCount(0);
  await expect(noticeEvidence.getByRole("button", { name: "이 회차 다시 준비" })).toHaveCount(0);
  await noticeEvidence.locator("summary").click();
  await expect(noticeEvidence.getByText("해제됨", { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "문서 변경 내역 열기" }).click();
  const panel = page.getByRole("complementary", { name: "문서 작업", exact: true });
  await panel.getByRole("button", { name: "변경안 검토" }).click();
  const review = panel.getByRole("region", { name: "변경 선택" });
  await expect(review.getByText("예약 공지", { exact: true })).toBeVisible();
  await review.getByText("변경 근거 1개").click();
  await expect(review.locator("blockquote")).toContainText("R2");
  await capture("notice-review", review);
  const approvals = [];
  page.on("request", (request) => {
    if (request.method() === "POST" && new URL(request.url()).pathname.endsWith("/approve"))
      approvals.push(request.url());
  });
  const accepted = page.waitForResponse(
    (r) => r.request().method() === "POST" && r.url().endsWith("/approve"),
  );
  await review.getByRole("button", { name: "확인", exact: true }).click();
  const document = await (await accepted).json();
  await expect(panel.getByRole("heading", { name: "확정", exact: true })).toBeVisible();
  expect(approvals).toHaveLength(1);
  expect(approvals[0]).toContain("/conversations/" + room + "/");
  await panel.getByRole("button", { name: "원래 회차 열기" }).click();
  await expect(page.getByRole("heading", { name: "선택한 회차" })).toBeVisible();
  await expect(page.getByText(originalRun, { exact: true })).toBeVisible();
  await page.getByRole("button", { name: "예약 목록으로" }).click();
  await page.getByRole("button", { name: "지금 확인" }).click();
  await expect(page.getByText("변경 없음", { exact: true }).first()).toBeVisible({
    timeout: 20_000,
  });
  expect(approvals).toHaveLength(1);
  return {
    room,
    rule: rule.id,
    run: document.notice_run_id,
    document: document.id,
    workbook: document.workbook_id,
    approved: document.draft_file_id,
  };
}
