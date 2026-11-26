import { type NextRequest } from "next/server";
import { emptyBody, execute, localRequest, reply } from "@/components/eval-console/upstream";

export async function POST(request: NextRequest, context: { params: Promise<{ caseId: string }> }) {
  if (!localRequest(request, true)) return reply({ error: "연결을 허용하지 않습니다." }, 403);
  if (!(await emptyBody(request)))
    return reply({ error: "사례 실행은 본문을 받지 않습니다." }, 400);
  return execute((await context.params).caseId);
}
