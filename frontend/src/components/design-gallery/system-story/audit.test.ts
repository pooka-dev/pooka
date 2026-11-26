import { afterEach, expect, it } from "vitest";

import { runAudit } from "./audit";

function box(element: HTMLElement, top: number, height: number) {
  element.getBoundingClientRect = () =>
    ({
      top,
      height,
      bottom: top + height,
      left: 0,
      right: 0,
      width: 0,
      x: 0,
      y: top,
      toJSON() {},
    }) as DOMRect;
}

function control(expect: number, top: number, height: number, name: string) {
  const element = document.createElement("button");
  element.dataset.expect = String(expect);
  element.dataset.auditName = name;
  box(element, top, height);
  return element;
}

afterEach(() => {
  document.body.innerHTML = "";
});

it("passes controls that match their step and share a center", () => {
  const root = document.createElement("div");
  const row = document.createElement("div");
  row.dataset.auditRow = "결정 쌍";
  row.append(control(36, 0, 36, "재개"), control(28, 4, 28, "열기"));
  root.append(row);
  document.body.append(root);

  expect(runAudit(root)).toEqual({ checked: 2, issues: [] });
});

it("reports a wrong height and a shifted center", () => {
  const root = document.createElement("div");
  const row = document.createElement("div");
  row.dataset.auditRow = "입력창 행동 줄";
  row.append(control(36, 0, 32, "이번만 전송"), control(28, 0, 28, "첨부"));
  root.append(row);
  document.body.append(root);

  const { issues } = runAudit(root);
  expect(issues.map((issue) => [issue.kind, issue.name])).toEqual([
    ["height", "이번만 전송"],
    ["center", "입력창 행동 줄"],
  ]);
});

it("allows taller controls when text is enlarged but still flags short ones", () => {
  const root = document.createElement("div");
  root.append(control(32, 0, 48, "저장"), control(36, 0, 30, "삭제"));
  document.body.append(root);

  expect(runAudit(root, { grow: true }).issues.map((issue) => issue.name)).toEqual(["삭제"]);
});

it("ignores overflow inside a named scroll region", () => {
  const root = document.createElement("div");
  const row = document.createElement("div");
  row.dataset.auditRow = "날짜 선택";
  row.style.overflowX = "auto";
  Object.defineProperty(row, "scrollWidth", { value: 600 });
  Object.defineProperty(row, "clientWidth", { value: 300 });
  root.append(row);
  document.body.append(root);

  expect(runAudit(root).issues).toEqual([]);
});
