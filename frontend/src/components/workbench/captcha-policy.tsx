import { useWorkspaceText } from "@/lib/workspace-copy";
import { fieldClass, selectClass } from "./shared";

export function CaptchaPolicy({ skip, onChange }: { skip: boolean; onChange: (skip: boolean) => void }) {
  const ui = useWorkspaceText();
  return (
    <label className={fieldClass}>
      {ui("CAPTCHA가 나타나면")}
      <select className={selectClass} value={skip ? "skip" : "manual"}
        onChange={(event) => onChange(event.target.value === "skip")}>
        <option value="manual">{ui("브라우저에서 직접 풀기")}</option>
        <option value="skip">{ui("이번 회차 건너뛰기")}</option>
      </select>
    </label>
  );
}
