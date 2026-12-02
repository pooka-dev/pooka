import { useWorkspaceText } from "@/lib/workspace-copy";
import { fieldClass, selectClass } from "./shared";

export type MonitorBrowser = "ego-lite" | "chrome";

export function MonitorBrowserSelect({ value, onChange }: {
  value: MonitorBrowser;
  onChange: (browser: MonitorBrowser) => void;
}) {
  const ui = useWorkspaceText();
  return (
    <label className={fieldClass}>
      {ui("웹 예약 브라우저")}
      <select className={selectClass} value={value} onChange={(e) => onChange(e.target.value === "chrome" ? "chrome" : "ego-lite")}>
        <option value="ego-lite">{ui("ego lite (권장)")}</option>
        <option value="chrome">{ui("Chrome 업무 프로필 (창 없이 읽기)")}</option>
      </select>
    </label>
  );
}
