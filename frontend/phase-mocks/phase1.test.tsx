import wire from "../../test-fixtures/phase-mocks/wire.json";
import { cleanup, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { openPhase, sampleFile } from "./test-screen";
import { createPhaseMock, monitor, room } from "./transport";

afterEach(() => vi.unstubAllGlobals());

function capturePreviews(mock: ReturnType<typeof createPhaseMock>) {
  const previews: { path: string; input: unknown }[] = [];
  const observe: typeof fetch = async (input, init) => {
    const response = await mock.fetch(input, init);
    if (String(input) === "/api" + monitor + "/proposals" && response.status === 201)
      previews.push({
        path: monitor + "/proposals/" + (await response.clone().json()).id,
        input: JSON.parse(String(init?.body)),
      });
    return response;
  };
  vi.stubGlobal("fetch", observe);
  return previews;
}

it("previews and confirms a checklist against the sample worker, then saves only its selected item", async () => {
  const mock = openPhase(1);
  const previews = capturePreviews(mock);
  const user = userEvent.setup();
  await user.type(screen.getByLabelText("예약 이름"), "주간 마감");
  await user.type(screen.getByLabelText("체크리스트 항목"), "발주서 확인\n마감표 저장");
  await user.click(screen.getByRole("button", { name: "예약 미리보기" }));
  const list = await screen.findByRole("list", { name: "게시할 체크리스트" });
  expect(
    within(list)
      .getAllByRole("listitem")
      .map((row) => row.textContent),
  ).toEqual(["발주서 확인", "마감표 저장"]);
  expect(previews[0]!.input).toEqual(wire.request);
  expect(mock.readChecklist()).toEqual([]);
  await user.click(screen.getByRole("button", { name: "예약 확정" }));
  const first = await screen.findByRole("checkbox", { name: "발주서 확인" });
  await user.click(first);
  expect(await screen.findByText("2개 중 1개 완료")).toBeInTheDocument();
  expect(screen.getByRole("checkbox", { name: "마감표 저장" })).not.toBeChecked();
  expect(mock.requests).toEqual([
    "POST /api" + monitor + "/proposals",
    "POST /api" + previews[0]!.path + "/confirm",
    "PATCH /api" + mock.latestRunPath() + "/0",
  ]);
});

it("masks the supported file and rejects a different file without offering it for download", async () => {
  const mock = openPhase(1);
  const user = userEvent.setup();
  await user.click(screen.getByText("파일 가명 사본과 복원"));
  const input = screen.getByLabelText("원본 또는 돌아온 사본");
  await user.upload(input, sampleFile("notice.txt", "text/plain"));
  await user.click(screen.getByRole("button", { name: "가명 사본 만들기" }));
  expect(await screen.findByRole("button", { name: "가명 사본 저장" })).toBeVisible();
  await user.upload(input, new File(["unsupported"], "other.txt", { type: "text/plain" }));
  await user.click(screen.getByRole("button", { name: "가명 사본 만들기" }));
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "예제 TXT 또는 그 가명 사본을 선택하세요.",
  );
  expect(screen.queryByRole("button", { name: "가명 사본 저장" })).not.toBeInTheDocument();
  expect(mock.requests).toEqual(
    Array(2).fill("POST /api/workbench/conversations/" + room + "/file-pseudonyms"),
  );
});

it("cancels a proposal before confirmation and keeps a second mock room independent", async () => {
  const mock = openPhase(1);
  const previews = capturePreviews(mock);
  const user = userEvent.setup();
  await user.type(screen.getByLabelText("예약 이름"), "취소할 마감");
  await user.type(screen.getByLabelText("체크리스트 항목"), "마감 확인");
  await user.click(screen.getByRole("button", { name: "예약 미리보기" }));
  await user.click(await screen.findByRole("button", { name: "취소" }));
  expect(await screen.findByRole("button", { name: "예약 다시 작성" })).toBeInTheDocument();
  expect(mock.readChecklist()).toEqual([]);
  expect(mock.requests).toEqual([
    "POST /api" + monitor + "/proposals",
    "DELETE /api" + previews[0]!.path,
  ]);
  const independent = createPhaseMock();
  expect(independent.requests).toEqual([]);
  const missing = await independent.fetch("/api" + previews[0]!.path + "/confirm", {
    method: "POST",
  });
  expect(missing.ok).toBe(false);
  expect(independent.readChecklist()).toEqual([]);
  expect((await mock.fetch("/api/unregistered")).ok).toBe(false);
  await expect(mock.fetch("https://example.invalid/anything")).rejects.toThrow("목업");
});

it("restores an issued copy only in the room that masked it", async () => {
  const owner = openPhase(1);
  const path = "/api/workbench/conversations/" + room + "/file-pseudonyms";
  const source = btoa("CONTACT: guest@example.test\nTOTAL: 15000\n");
  const send = (mock: ReturnType<typeof createPhaseMock>, operation: string, data: string) =>
    mock.fetch(path, { method: "POST", body: JSON.stringify({ operation, format: "txt", data }) });

  const issued = await (await send(owner, "mask", source)).json();
  expect(atob(issued.data)).toMatch(/\[FILE_PII_[0-9a-f]{32}\]/);
  expect(atob(issued.data)).not.toContain("guest@example.test");
  expect((await send(owner, "verify", issued.data)).ok).toBe(true);
  expect(await (await send(owner, "restore", issued.data)).json()).toMatchObject({
    changed: 1,
    unresolved: 0,
    data: source,
  });

  cleanup();
  const fresh = openPhase(1);
  const user = userEvent.setup();
  await user.click(screen.getByText("파일 가명 사본과 복원"));
  await user.upload(
    screen.getByLabelText("원본 또는 돌아온 사본"),
    new File([atob(issued.data)], "가명-사본.txt", { type: "text/plain" }),
  );
  await user.click(screen.getByRole("button", { name: "가명 사본 검사" }));
  expect(await screen.findByRole("alert")).toHaveTextContent(
    "검사할 수 없는 가명 표기가 있습니다.",
  );
  await user.click(screen.getByRole("button", { name: "원래 값 복원" }));
  expect(await screen.findByText("복원 0건 · 확인이 필요한 표기 1건")).toBeInTheDocument();
  // A reset/new room cannot resolve the copy, even after masking the same source itself.
  for (const issuedInFreshRoom of [false, true]) {
    if (issuedInFreshRoom) {
      const local = await (await send(fresh, "mask", source)).json();
      expect(local.data).not.toBe(issued.data);
    }
    expect((await send(fresh, "verify", issued.data)).status).toBe(400);
    const restored = await (await send(fresh, "restore", issued.data)).json();
    expect(restored).toMatchObject({ changed: 0, unresolved: 1, data: issued.data });
  }
});

it("binds cancellation and confirmation to separate previews and keeps each run's checked items", async () => {
  const mock = openPhase(1);
  const base = "/api" + monitor + "/proposals";
  const preview = async (label: string) => {
    const response = await mock.fetch(base, {
      method: "POST",
      body: JSON.stringify({
        name: label,
        url: "",
        interval_minutes: 1440,
        timezone: "Asia/Seoul",
        at_time: "16:00",
        weekday: 4,
        task: { kind: "checklist", instruction: label, items: [label] },
      }),
    });
    expect(response.status).toBe(201);
    return (await response.json()).id as string;
  };
  const confirm = (id: string) => mock.fetch(base + "/" + id + "/confirm", { method: "POST" });
  const cancel = (id: string) => mock.fetch(base + "/" + id, { method: "DELETE" });
  const a = await preview("취소한 마감");
  expect((await cancel(a)).status).toBe(204);
  const b = await preview("첫 번째 목록");
  expect((await confirm(a)).status).toBe(409);
  expect(a).not.toEqual(b);
  const unknown = crypto.randomUUID();
  expect((await confirm(unknown)).status).toBe(404);
  expect((await cancel(unknown)).status).toBe(404);
  const c = await preview("두 번째 목록");
  const second = await (await confirm(b)).json();
  const firstPath = mock.latestRunPath();
  await mock.fetch("/api" + firstPath + "/0", {
    method: "PATCH",
    body: JSON.stringify({ checked: true }),
  });
  const third = await (await confirm(c)).json();
  const nextPath = mock.latestRunPath();
  expect(nextPath).not.toBe(firstPath);
  expect(third.id).not.toBe(second.id);
  const wrongPath = firstPath.replace(second.id, third.id);
  expect(
    (
      await mock.fetch("/api" + wrongPath + "/0", {
        method: "PATCH",
        body: JSON.stringify({ checked: false }),
      })
    ).status,
  ).toBe(404);
  expect(await (await confirm(b)).json()).toEqual(second);
  expect((await cancel(b)).status).toBe(409);
  expect(mock.readChecklist(firstPath)).toEqual([{ label: "첫 번째 목록", checked: true }]);
  expect(mock.readChecklist(nextPath)).toEqual([{ label: "두 번째 목록", checked: false }]);
});

it("rejects a missing, blank, oversized instruction or multiline item and preserves a distinct valid instruction", async () => {
  const mock = openPhase(1);
  const base = "/api" + monitor + "/proposals";
  const submit = (task: Record<string, unknown>) =>
    mock.fetch(base, {
      method: "POST",
      body: JSON.stringify({ ...wire.request, task: { ...wire.request.task, ...task } }),
    });
  for (const instruction of [undefined, "", "  ", "📌".repeat(2049)]) {
    expect((await submit({ instruction })).status).toBe(422);
  }
  for (const item of ["검토\n승인", "검토\r승인"]) {
    expect((await submit({ items: [item] })).status).toBe(422);
  }
  const instruction = "📌".repeat(2048);
  const response = await submit({
    instruction: "  " + instruction + " ",
    items: ["  발주서 확인  "],
  });
  expect(response.status).toBe(201);
  const { id } = await response.json();
  const rule = await (await mock.fetch(base + "/" + id + "/confirm", { method: "POST" })).json();
  expect(rule.name).toBe(wire.request.name);
  expect(rule.task.instruction).toBe(instruction);
  expect(rule.task.items).toEqual(["발주서 확인"]);
});
