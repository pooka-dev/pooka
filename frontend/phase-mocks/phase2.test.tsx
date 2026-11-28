import { IncomingMessage, ServerResponse } from "node:http";
import { Socket } from "node:net";
import { serveDownload } from "./downloads";
import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { openPhase, sampleFile } from "./test-screen";
import wire from "../../test-fixtures/phase-mocks/wire.json";
import { room } from "./transport";

afterEach(() => vi.unstubAllGlobals());

it("offers a redacted image and hands the extracted evidence to document review", async () => {
  const mock = openPhase(2);
  const user = userEvent.setup();
  await user.click(screen.getByText("이미지 공지에서 근거 추출"));
  await user.upload(screen.getByLabelText("이미지 선택"), sampleFile("notice.png", "image/png"));
  await user.click(screen.getByRole("button", { name: "글 읽고 가리기" }));
  expect(await screen.findByText("2줄 인식 · 1줄 가림")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "추출한 글 확인" })).toHaveAttribute(
    "href",
    "/api/files/" + wire.image.source_file_id,
  );
  expect(screen.getByRole("link", { name: "가림 이미지 확인" })).toHaveAttribute(
    "href",
    "/api/files/" + wire.image.redacted_file_id,
  );
  await user.click(screen.getByRole("button", { name: "근거로 사용" }));
  expect(screen.getByText("문서 근거로 선택한 파일 · OCR-근거.txt")).toBeInTheDocument();
  expect(mock.evidenceReceived).toEqual([wire.image.source_file_id]);
  expect(mock.requests).toEqual([
    "POST /api/files/upload",
    "POST /api/workbench/conversations/" + room + "/documents/image-redactions",
  ]);
});

it("an unreadable example shows the refusal and cannot be attached as evidence", async () => {
  const mock = openPhase(2);
  const user = userEvent.setup();
  await user.click(screen.getByText("이미지 공지에서 근거 추출"));
  await user.upload(screen.getByLabelText("이미지 선택"), sampleFile("uncertain.png", "image/png"));
  await user.click(screen.getByRole("button", { name: "글 읽고 가리기" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("판독할 수 있는 글줄이 없습니다.");
  expect(screen.queryByRole("button", { name: "근거로 사용" })).not.toBeInTheDocument();
  expect(screen.queryByRole("link", { name: "가림 이미지 확인" })).not.toBeInTheDocument();
  expect(mock.evidenceReceived).toEqual([]);
  expect(mock.requests).toHaveLength(2);
});

it("serves the same Korean evidence as UTF-8 when its UUID link is opened directly", () => {
  const request = new IncomingMessage(new Socket());
  request.method = "GET";
  request.url = "/api/files/" + wire.image.source_file_id + "?from=room";
  const response = new ServerResponse(request);
  const next = vi.fn();
  serveDownload(request, response, next);
  expect(request.url).toBe("/api/files/evidence.txt");
  expect(response.getHeader("Content-Type")).toBe("text/plain; charset=utf-8");
  expect(next).toHaveBeenCalledOnce();
});
