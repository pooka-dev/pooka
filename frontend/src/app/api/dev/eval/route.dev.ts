import { type NextRequest } from "next/server";
import { localRequest, reply, snapshot } from "@/components/eval-console/upstream";

export async function GET(request: NextRequest) {
  if (!localRequest(request)) return reply({ error: "연결을 허용하지 않습니다." }, 403);
  return reply(await snapshot());
}
