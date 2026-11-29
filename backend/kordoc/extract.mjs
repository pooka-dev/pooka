import { readFile } from "node:fs/promises";
import { convertToHwpx, detectFormat, detectOle2Format, detectZipFormat, parse, renderDocument } from "kordoc";

async function detectDocumentType(input) {
  const container = detectFormat(input);
  if (container === "hwpx") return detectZipFormat(input);
  if (container === "hwp") return detectOle2Format(input);
  return container;
}

function hancomType(type) {
  return type === "hwp3" ? "hwp" : type;
}

const [filename, expectedType, output, page] = process.argv.slice(2);
if (expectedType !== "hwp" && expectedType !== "hwpx") {
  process.exit(2);
}

const bytes = await readFile(filename);
const input = bytes.buffer.slice(bytes.byteOffset, bytes.byteOffset + bytes.byteLength);
const detectedType = await detectDocumentType(input);
if (hancomType(detectedType) !== expectedType) {
  process.exit(2);
}

if (output === "svg") {
  const index = Number(page);
  if (detectedType === "hwp3" || !Number.isInteger(index) || index < 1 || index > 100) {
    process.exit(2);
  }
  const result = await renderDocument(input, { format: "svg", pages: [index], maxImageBytes: 1024 * 1024 });
  if (result.assets.length !== 1) process.exit(2);
  process.stdout.write(result.assets[0].data);
} else if (output === "hwpx" && expectedType === "hwp") {
  const converted = await convertToHwpx(input, { engine: "kordoc" });
  process.stdout.write(converted.mode === "preserve" ? "P" : "C");
  process.stdout.write(Buffer.from(converted.data));
  process.exitCode = 0;
} else {
  const result = await parse(input, { filePath: filename, images: false, ocr: false });
  if (!result.success || hancomType(result.fileType) !== expectedType) {
    process.exit(2);
  }

  process.stdout.write(result.markdown);
}
