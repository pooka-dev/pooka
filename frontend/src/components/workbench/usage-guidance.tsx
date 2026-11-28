import { useWorkspaceText } from "@/lib/workspace-copy";
import { disclosureClass, hintClass } from "./shared";

const links = [
  {
    name: "Claude Code",
    href: "https://support.claude.com/en/articles/14553413-claude-code-cheatsheet",
  },
  {
    name: "Codex",
    href: "https://help.openai.com/en/articles/20001625-understanding-chatgpt-and-codex-usage-limits",
  },
];

export function UsageGuidance() {
  const ui = useWorkspaceText();
  return (
    <details>
      <summary className={disclosureClass}>{ui("사용량 확인")}</summary>
      <p className={hintClass}>{ui("계정의 남은 한도와 초기화 시각은 사용 중인 공급자에서 확인하세요.")}</p>
      <ul className="text-body flex flex-wrap gap-x-3 gap-y-1">
        {links.map(({ name, href }) => (
          <li key={name}>
            <a
              className="text-link underline underline-offset-2"
              href={href}
              target="_blank"
              rel="noreferrer"
            >
              {ui("{0} 공식 안내", [name])}
            </a>
          </li>
        ))}
      </ul>
    </details>
  );
}
