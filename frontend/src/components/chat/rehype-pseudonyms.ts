import type { PseudonymMatcher } from "@/components/workbench/pseudonym-hover";

interface HastText {
  type: "text";
  value: string;
}

interface HastElement {
  type: "element";
  tagName: string;
  properties: Record<string, unknown>;
  children: HastNode[];
}

interface HastParent {
  type: string;
  children?: HastNode[];
}

type HastNode = HastText | HastElement | HastParent;

/** Text under these elements is left alone: code keeps its literal text, and links cannot hold buttons. */
const SKIPPED_TAGS = new Set(["code", "pre", "a", "button"]);

function splitText(node: HastText, matcher: PseudonymMatcher): HastNode[] | null {
  const parts = node.value.split(matcher.pattern);
  if (parts.length <= 1) return null;
  const out: HastNode[] = [];
  for (const part of parts) {
    if (!part) continue;
    const token = matcher.tokens.get(part);
    out.push(
      token
        ? {
            type: "element",
            tagName: "span",
            properties: { dataPseudonymToken: token },
            children: [{ type: "text", value: part }],
          }
        : { type: "text", value: part },
    );
  }
  return out;
}

function visit(node: HastParent, matcher: PseudonymMatcher): void {
  if (!node.children) return;
  const next: HastNode[] = [];
  for (const child of node.children) {
    if (child.type === "text") {
      const split = splitText(child as HastText, matcher);
      if (split) {
        next.push(...split);
        continue;
      }
    } else if (child.type === "element") {
      if (!SKIPPED_TAGS.has((child as HastElement).tagName)) visit(child as HastParent, matcher);
    } else {
      visit(child as HastParent, matcher);
    }
    next.push(child);
  }
  node.children = next;
}

/** Marks restored original values as `span[data-pseudonym-token]` so the renderer can show the token. */
export function rehypePseudonyms(matcher: PseudonymMatcher | null) {
  return () => (tree: HastParent) => {
    if (matcher) visit(tree, matcher);
  };
}
