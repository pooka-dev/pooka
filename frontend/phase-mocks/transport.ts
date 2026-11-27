import { createFilePseudonyms } from "./file-pseudonyms";
import wire from "../../test-fixtures/phase-mocks/wire.json";
import { createSchedules, monitor, workbench } from "./schedules";
export { monitor, recurrence, room } from "./schedules";

const imageIds = {
  notice: "10000000-0000-4000-8000-000000000007",
  uncertain: "10000000-0000-4000-8000-000000000008",
};
const samplePngHash = "0389e6255fdadbe026f56c378bdede2c31293b178a5434c54235152b5680dd72";

const uncertainPngHash = "44edffbdf1463085ded23b0b7ad2ad6f740301303e747a179011c9cb1d479585";

const reject = (message: string) => Response.json({ detail: message }, { status: 422 });

function bytes(file: File): Promise<ArrayBuffer> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result as ArrayBuffer);
    reader.onerror = () => reject(reader.error);
    reader.readAsArrayBuffer(file);
  });
}

async function hash(value: ArrayBuffer) {
  const digest = new Uint8Array(await crypto.subtle.digest("SHA-256", value));
  return Array.from(digest, (byte) => byte.toString(16).padStart(2, "0")).join("");
}

/** One disposable room per preview or test. Unknown requests have no network fallback. */
export function createPhaseMock() {
  const filePseudonyms = createFilePseudonyms();
  const schedules = createSchedules();
  let issuedEvidence = false;
  const uploaded = new Set<string>();
  const evidenceReceived: string[] = [];
  const requests: string[] = [];

  const fetch: typeof globalThis.fetch = async (input, init) => {
    const url = new URL(input instanceof Request ? input.url : String(input), location.origin);
    const { pathname } = url;
    const method = init?.method ?? "GET";
    const route = method + " " + pathname;
    requests.push(route);
    if (url.origin !== location.origin || !pathname.startsWith("/api/"))
      throw new Error("목업에 정의되지 않은 요청입니다.");
    if (route === "POST /api/files/upload") {
      const file = init?.body instanceof FormData ? init.body.get("file") : null;
      if (!(file instanceof File) || file.size > 10000)
        return reject("이미지를 판독할 수 없습니다. 예제 PNG를 선택하세요.");
      const digest = await hash(await bytes(file));
      const id =
        digest === samplePngHash
          ? imageIds.notice
          : digest === uncertainPngHash
            ? imageIds.uncertain
            : null;
      if (!id) return reject("예제 PNG 또는 판독 보류 PNG를 선택하세요.");
      uploaded.add(id);
      return Response.json(
        {
          id,
          filename: file.name,
          mime_type: "image/png",
          size: file.size,
          file_type: "image",
        },
        { status: 201 },
      );
    }

    const body = typeof init?.body === "string" ? JSON.parse(init.body) : {};
    if (pathname.startsWith("/api" + monitor + "/"))
      return schedules.request(method, pathname.slice(4), body);

    if (route === "POST /api" + workbench + "/file-pseudonyms") {
      return filePseudonyms(body);
    }
    if (
      route === "POST /api" + workbench + "/documents/image-redactions" &&
      uploaded.has(body.image_id)
    ) {
      if (body.image_id === imageIds.uncertain) return reject("판독할 수 있는 글줄이 없습니다.");
      issuedEvidence = true;
      return Response.json(wire.image, { status: 201 });
    }
    return reject("목업에 정의되지 않은 요청입니다.");
  };
  return {
    fetch,
    requests,
    evidenceReceived,
    acceptEvidence(id: string) {
      if (!issuedEvidence || id !== wire.image.source_file_id)
        throw new Error("발급한 근거를 찾을 수 없습니다.");
      evidenceReceived.push(id);
    },
    readChecklist: schedules.readChecklist,
    latestRunPath: schedules.latestRunPath,
  };
}

export type PhaseMock = ReturnType<typeof createPhaseMock>;
