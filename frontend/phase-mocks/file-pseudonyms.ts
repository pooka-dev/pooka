const plain = "CONTACT: guest@example.test\nTOTAL: 15000\n";
const copy = /^CONTACT: (\[FILE_PII_[0-9a-f]{32}\])\nTOTAL: 15000\n$/u;
const reject = (detail: string) => Response.json({ detail }, { status: 400 });

/** Each mock room owns the mapping for its one supported plaintext fixture. */
export function createFilePseudonyms() {
  let issuedToken: string | undefined;
  return async (body: { operation?: string; format?: string; data?: string }) => {
    if (body.format !== "txt" || typeof body.data !== "string")
      return reject("예제 TXT 또는 그 가명 사본을 선택하세요.");
    let input: string;
    try {
      input = atob(body.data);
    } catch {
      return reject("예제 TXT 또는 그 가명 사본을 선택하세요.");
    }

    const token = copy.exec(input)?.[1];
    let result = input;
    let changed = 0;
    let unresolved = 0;
    switch (body.operation) {
      case "mask":
        if (input !== plain) return reject("예제 TXT 또는 그 가명 사본을 선택하세요.");
        issuedToken ??= "[FILE_PII_" + crypto.randomUUID().replaceAll("-", "") + "]";
        result = plain.replace("guest@example.test", issuedToken);
        changed = 1;
        break;
      case "verify":
        if (!token || token !== issuedToken) return reject("검사할 수 없는 가명 표기가 있습니다.");
        break;
      case "restore":
        if (!token) return reject("예제 TXT 또는 그 가명 사본을 선택하세요.");
        if (token === issuedToken) {
          result = plain;
          changed = 1;
        } else {
          unresolved = 1;
        }
        break;
      default:
        return reject("예제 TXT 또는 그 가명 사본을 선택하세요.");
    }
    const digest = new Uint8Array(
      await crypto.subtle.digest("SHA-256", new TextEncoder().encode(result)),
    );
    return Response.json({
      operation: body.operation,
      changed,
      unresolved,
      sha256: Array.from(digest, (b) => b.toString(16).padStart(2, "0")).join(""),
      filename: body.operation === "restore" ? "원래-값-파일.txt" : "가명-사본.txt",
      data: body.operation === "verify" ? null : btoa(result),
    });
  };
}
