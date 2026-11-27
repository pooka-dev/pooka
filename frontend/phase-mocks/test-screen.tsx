import { readFileSync } from "node:fs";
import path from "node:path";
import { webcrypto } from "node:crypto";
import { render } from "@testing-library/react";
import { vi } from "vitest";
import { PhaseScreen } from "./screens";
import { createPhaseMock } from "./transport";

export function openPhase(phase: 1 | 2) {
  const mock = createPhaseMock();
  vi.stubGlobal("fetch", mock.fetch);
  vi.stubGlobal("crypto", webcrypto);
  render(<PhaseScreen phase={phase} mock={mock} />);
  return mock;
}

export function sampleFile(name: string, type: string) {
  const contents = readFileSync(
    path.join(__dirname, "../../test-fixtures/phase-mocks/samples", name),
  );
  return new File([new Uint8Array(contents)], name, { type });
}
