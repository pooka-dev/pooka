"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import { fieldClass, hintClass, selectClass } from "./shared";

/**
 * How Antigravity CLI signs in. Only the Google account sign-in runs in the app; a Google Cloud
 * project needs the CLI's own screens, and a Gemini API key goes to POOKA's Google API runner.
 */
export type AntigravityMethod = "google" | "cloud" | "api-key";

const methods: { id: AntigravityMethod; label: string }[] = [
  { id: "google", label: "Google 계정" },
  { id: "cloud", label: "Google Cloud 프로젝트" },
  { id: "api-key", label: "Gemini API 키" },
];

export function AntigravityMethodSelect({ value, onChange, disabled }: {
  value: AntigravityMethod;
  onChange: (method: AntigravityMethod) => void;
  disabled?: boolean;
}) {
  const ui = useWorkspaceText();
  return (
    <div className="max-w-sm space-y-1">
      <label className={fieldClass}>{ui("로그인 방식")}
        <select className={selectClass} value={value} disabled={disabled}
          onChange={(event) => onChange(event.target.value as AntigravityMethod)}>
          {methods.map((method) => <option key={method.id} value={method.id}>{ui(method.label)}</option>)}
        </select>
      </label>
      {value === "cloud" && (
        <p className={hintClass}>
          {ui("터미널에서 Use a Google Cloud project를 고른 뒤 프로젝트와 결제 방식을 정하세요.")}
        </p>
      )}
      {value === "api-key" && (
        <p className={hintClass}>
          {ui("Gemini API 키는 Antigravity CLI에 넘기지 않습니다. 실행 환경의 Google API에 키를 연결하면 POOKA가 Gemini API로 직접 채팅합니다.")}
        </p>
      )}
    </div>
  );
}
