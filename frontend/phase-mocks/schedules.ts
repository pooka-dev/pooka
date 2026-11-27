import { z } from "zod";
import wire from "../../test-fixtures/phase-mocks/wire.json";
import type { RunChecklistItem } from "@/lib/schedule/contract";

export const room = "10000000-0000-4000-8000-000000000001";
export const workbench = "/workbench/conversations/" + room;
export const monitor = workbench + "/monitors";
export const recurrence = {
  interval_minutes: 1440,
  timezone: "Asia/Seoul",
  at_time: "16:00",
  weekday: 4,
};
type Rule = typeof wire.confirmed;
type Proposal = { state: "review" | "cancelled" | "confirmed"; rule: Rule; runPath?: string };
// The fixture supports one local weekly checklist. Validate the wire fields before issuing an ID.
const text = (max: number) =>
  z
    .string()
    .trim()
    .min(1)
    .refine((value) => Array.from(value).length <= max);
const sampleRequest = z
  .object({
    name: text(120),
    url: z.literal(""),
    interval_minutes: z.literal(recurrence.interval_minutes),
    timezone: z.literal(recurrence.timezone),
    at_time: z.literal(recurrence.at_time),
    weekday: z.literal(recurrence.weekday),
    selector: z.literal(wire.confirmed.selector).optional(),
    summary_engine: z.literal("diff").optional(),
    allow_external: z.literal(false).optional(),
    external_consent_destination: z.null().optional(),
    account: z.null().optional(),
    response_scope: z.null().optional(),
    task: z
      .object({
        kind: z.literal("checklist"),
        instruction: text(2048),
        items: z
          .array(text(160).refine((value) => !/[\r\n]/u.test(value)))
          .min(1)
          .max(20),
        source_id: z.null().optional(),
        operation: z.null().optional(),
        change: z.null().optional(),
      })
      .strict(),
  })
  .strict();
const checklistUpdate = z.object({ checked: z.boolean() }).strict();
const error = (status: number, detail: string) => Response.json({ detail }, { status });
const empty = () => new Response(null, { status: 204 });

export function createSchedules() {
  const proposals = new Map<string, Proposal>();
  const runs = new Map<string, RunChecklistItem[]>();
  let latest = "";

  function preview(body: unknown) {
    const request = sampleRequest.safeParse(body);
    if (!request.success) return error(422, "이 예제는 매주 금요일 16:00 체크리스트를 사용합니다.");
    const { name, task } = request.data;
    const id = crypto.randomUUID();
    const rule = {
      ...wire.confirmed,
      id: crypto.randomUUID(),
      name,
      task: { ...wire.confirmed.task, ...task },
    };
    proposals.set(id, { state: "review", rule });
    return Response.json({ ...wire.proposal, id }, { status: 201 });
  }

  function decide(id: string, confirming: boolean) {
    const proposal = proposals.get(id);
    if (!proposal) return error(404, "예약 제안을 찾을 수 없습니다.");
    if (!confirming) {
      if (proposal.state === "confirmed")
        return error(409, "이미 등록한 예약입니다. 예약 목록에서 변경하세요.");
      proposal.state = "cancelled";
      return empty();
    }
    if (proposal.state === "cancelled")
      return error(409, "만료되거나 취소된 제안입니다. 새 예약을 검토하세요.");
    if (proposal.runPath === undefined) {
      proposal.runPath =
        monitor + "/" + proposal.rule.id + "/runs/" + crypto.randomUUID() + "/checklist";
      const items = proposal.rule.task.items.map((label) => ({ label, checked: false }));
      runs.set(proposal.runPath, items);
      proposal.state = "confirmed";
    }
    latest = proposal.runPath;
    return Response.json(proposal.rule);
  }

  function request(method: string, path: string, body: unknown) {
    const segments = path.slice(monitor.length + 1).split("/");
    const [resource, id, action] = segments;
    if (resource === "proposals" && segments.length === 1 && method === "POST")
      return preview(body);
    if (resource === "proposals" && id) {
      if (segments.length === 3 && action === "confirm" && method === "POST")
        return decide(id, true);
      if (segments.length === 2 && method === "DELETE") return decide(id, false);
    }
    if (
      method === "PATCH" &&
      id === "runs" &&
      segments[3] === "checklist" &&
      segments.length === 5
    ) {
      const runPath = path.slice(0, path.lastIndexOf("/"));
      const items = runs.get(runPath);
      if (!items) return error(404, "이 회차를 찾을 수 없습니다.");
      const indexText = segments[4] ?? "";
      const item = items[Number(indexText)];
      const update = checklistUpdate.safeParse(body);
      if (!/^\d+$/.test(indexText) || !item || !update.success)
        return error(422, "이 회차의 항목을 찾을 수 없습니다.");
      item.checked = update.data.checked;
      return empty();
    }
    return error(422, "목업에 정의되지 않은 요청입니다.");
  }

  return {
    request,
    latestRunPath: () => latest,
    readChecklist: (path = latest) => runs.get(path)?.map((item) => ({ ...item })) ?? [],
  };
}
