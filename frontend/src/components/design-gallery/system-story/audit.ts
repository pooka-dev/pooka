/**
 * In-page audit for the design-system scene. Controls declare `data-expect="28|32|36|40"`;
 * combination rows declare `data-audit-row`. The audit checks each control's outer height,
 * that controls in one row share a vertical center, and that no row overflows its box.
 */
export type AuditIssue = {
  kind: "height" | "center" | "overflow";
  name: string;
  detail: string;
};

export type AuditResult = { checked: number; issues: AuditIssue[] };

const HEIGHT_TOLERANCE = 0.5;
const CENTER_TOLERANCE = 1;

function label(element: Element): string {
  return (
    element.getAttribute("data-audit-name") ??
    element.getAttribute("aria-label") ??
    element.textContent?.trim().slice(0, 24) ??
    element.tagName.toLowerCase()
  );
}

/**
 * `grow` allows controls to be taller than expected (text zoom or long labels) while still
 * failing anything shorter than its step.
 */
export function runAudit(root: HTMLElement, { grow = false } = {}): AuditResult {
  const issues: AuditIssue[] = [];
  const controls = [...root.querySelectorAll<HTMLElement>("[data-expect]")];

  for (const control of controls) {
    const expected = Number(control.dataset.expect);
    const height = control.getBoundingClientRect().height;
    const tooShort = height < expected - HEIGHT_TOLERANCE;
    const tooTall = !grow && height > expected + HEIGHT_TOLERANCE;
    if (tooShort || tooTall) {
      issues.push({
        kind: "height",
        name: label(control),
        detail: `${expected}px 기대 · ${Math.round(height * 10) / 10}px`,
      });
    }
  }

  for (const row of root.querySelectorAll<HTMLElement>("[data-audit-row]")) {
    const name = row.dataset.auditRow ?? label(row);
    const members = [...row.querySelectorAll<HTMLElement>("[data-expect]")].filter(
      (member) =>
        member.closest("[data-audit-row]") === row && !member.hasAttribute("data-audit-free"),
    );
    if (members.length > 1 && !grow) {
      const centers = members.map((member) => {
        const box = member.getBoundingClientRect();
        return box.top + box.height / 2;
      });
      const spread = Math.max(...centers) - Math.min(...centers);
      if (spread > CENTER_TOLERANCE) {
        issues.push({
          kind: "center",
          name,
          detail: `가운데 축 차이 ${Math.round(spread * 10) / 10}px`,
        });
      }
    }
    // A named scroll region (day grid, date strip) may be wider than its box on purpose.
    const scrolls = ["auto", "scroll"].includes(getComputedStyle(row).overflowX);
    if (!scrolls && row.scrollWidth > row.clientWidth + 1) {
      issues.push({
        kind: "overflow",
        name,
        detail: `가로 넘침 ${row.scrollWidth - row.clientWidth}px`,
      });
    }
  }

  return { checked: controls.length, issues };
}
