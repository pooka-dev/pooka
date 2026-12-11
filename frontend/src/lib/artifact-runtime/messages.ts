/** A value an artifact reported, shown as one plain line (P04: first line, 200 chars, no controls). */
export function artifactErrorText(value: unknown): string {
  const text = typeof value === "string" ? value : String(value ?? "");
  const line = (text.split(/[\r\n\u2028\u2029]/, 1)[0] ?? "")
    .replace(/[\u0000-\u001f\u007f-\u009f]|\p{Cf}/gu, "")
    .trim();
  return line.length > 200 ? `${line.slice(0, 200)}…` : line;
}
