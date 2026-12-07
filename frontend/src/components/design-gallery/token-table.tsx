"use client";

import { useEffect, useState } from "react";

/**
 * Lists the product design tokens with the values the browser resolves right now, so the page
 * shows what `globals.css` (and the selected theme) actually ships rather than a copy.
 */
const GROUPS: {
  title: string;
  tokens: { name: string; use: string; kind: "color" | "size" | "text" | "shadow" }[];
}[] = [
  {
    title: "색",
    tokens: [
      { name: "--color-background", use: "앱 배경", kind: "color" },
      { name: "--color-card", use: "카드·입력·패널", kind: "color" },
      { name: "--color-foreground", use: "글자·기본 버튼", kind: "color" },
      { name: "--color-muted", use: "보조 면·선택·트랙", kind: "color" },
      { name: "--color-muted-foreground", use: "보조 글자", kind: "color" },
      { name: "--color-border", use: "구분선·보조 버튼 경계", kind: "color" },
      { name: "--color-input", use: "필수 입력 경계", kind: "color" },
      { name: "--color-ring", use: "초점 윤곽", kind: "color" },
      { name: "--color-link", use: "본문 링크", kind: "color" },
      { name: "--color-destructive", use: "삭제 버튼·오류 글자", kind: "color" },
      { name: "--color-status-warning", use: "주의 글자·칩", kind: "color" },
      { name: "--color-status-danger", use: "오류 상태 글자·칩", kind: "color" },
      { name: "--color-status-success", use: "성공 글자·칩", kind: "color" },
      { name: "--color-scrim", use: "대화상자 가림막", kind: "color" },
    ],
  },
  {
    title: "높이·반경",
    tokens: [
      { name: "--spacing-control-compact", use: "보조 조작 · size=compact", kind: "size" },
      { name: "--spacing-control", use: "일반 조작 · size=default", kind: "size" },
      { name: "--spacing-control-decision", use: "결정 조작 · size=decision", kind: "size" },
      { name: "--spacing-bar", use: "작업줄", kind: "size" },
      { name: "--radius-card", use: "카드·패널 표면", kind: "size" },
      { name: "--radius-dialog", use: "대화상자·두 줄 입력창", kind: "size" },
    ],
  },
  {
    title: "글자 역할",
    tokens: [
      { name: "--text-title", use: "text-title · 화면 제목", kind: "text" },
      { name: "--text-heading", use: "text-heading · 구역·카드 제목", kind: "text" },
      { name: "--text-body", use: "text-body · 본문·판단값", kind: "text" },
      { name: "--text-meta", use: "text-meta · 메타·열 제목", kind: "text" },
    ],
  },
  {
    title: "그림자",
    tokens: [
      { name: "--shadow-raised", use: "선택한 세그먼트", kind: "shadow" },
      { name: "--shadow-menu", use: "메뉴·팝오버", kind: "shadow" },
      { name: "--shadow-dialog", use: "대화상자", kind: "shadow" },
    ],
  },
];

export function TokenTable() {
  const [values, setValues] = useState<Record<string, string>>({});

  useEffect(() => {
    const read = () => {
      const style = getComputedStyle(document.documentElement);
      const next: Record<string, string> = {};
      const probe = document.createElement("span");
      probe.style.position = "absolute";
      probe.style.visibility = "hidden";
      probe.style.pointerEvents = "none";
      document.body.appendChild(probe);
      try {
        for (const group of GROUPS) {
          for (const token of group.tokens) {
            if (token.kind === "text") {
              probe.style.fontSize = `var(${token.name})`;
              probe.style.lineHeight = `var(${token.name}--line-height)`;
              const computed = getComputedStyle(probe);
              if (computed.fontSize && computed.lineHeight) {
                next[token.name] = `${computed.fontSize} / ${computed.lineHeight}`;
                continue;
              }
            }
            const value = style.getPropertyValue(token.name).trim();
            const line = style.getPropertyValue(`${token.name}--line-height`).trim();
            next[token.name] = line ? `${value} / ${line}` : value;
          }
        }
      } finally {
        probe.remove();
      }
      setValues(next);
    };
    read();
    // Re-read when the gallery switches theme or the root base size / UI scale changes.
    const host = document.querySelector("[data-design-gallery]");
    const observer = new MutationObserver(read);
    if (host) observer.observe(host, { attributes: true, attributeFilter: ["data-gallery-theme"] });
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ["style", "class"] });
    return () => observer.disconnect();
  }, []);

  return (
    <div className="space-y-4" data-token-table>
      {GROUPS.map((group) => (
        <section key={group.title} className="min-w-0 space-y-2">
          <h4 className="ds-control-text font-medium">{group.title}</h4>
          <div className="overflow-x-auto">
            <table className="ds-body w-full border-collapse">
              <tbody>
                {group.tokens.map((token) => (
                  <tr key={token.name} className="border-b last:border-b-0">
                    <td className="w-8 py-1.5 pr-2 align-middle">
                      {token.kind === "color" ? (
                        <span
                          aria-hidden
                          className="block size-6 rounded-[4px] border"
                          style={{ background: `var(${token.name})` }}
                        />
                      ) : token.kind === "shadow" ? (
                        <span
                          aria-hidden
                          className="bg-card block size-6 rounded-[4px]"
                          style={{ boxShadow: `var(${token.name})` }}
                        />
                      ) : null}
                    </td>
                    <td className="py-1.5 pr-3 align-middle">
                      <code className="ds-code">{token.name}</code>
                    </td>
                    <td className="py-1.5 pr-3 align-middle">
                      <code className="ds-code text-muted-foreground wrap-anywhere">
                        {values[token.name] || "—"}
                      </code>
                    </td>
                    <td className="ds-meta py-1.5 align-middle">{token.use}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      ))}
    </div>
  );
}
