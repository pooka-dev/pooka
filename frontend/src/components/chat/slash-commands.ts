import type { UserSlashCommandRecord } from "@/lib/slash-commands-api";

export type SlashCommandAction =
  | { kind: "client"; run: (ctx: SlashCommandContext) => void }
  | { kind: "send-as-message"; replaceWith: string };

export interface SlashCommand {
  /** No leading slash — e.g. "clear", "regen". */
  name: string;
  description: string;
  aliases?: string[];
  action: SlashCommandAction;
  source?: "builtin" | "custom";
}

export interface SlashCommandContext {
  clearChat: () => void;
  regenerateLast: () => void;
  openSettings: () => void;
}

export const BUILTIN_COMMANDS: SlashCommand[] = [
  {
    name: "clear",
    description: "Clear the current chat (does not delete the conversation).",
    aliases: ["reset"],
    action: { kind: "client", run: (ctx) => ctx.clearChat() },
    source: "builtin",
  },
  {
    name: "regen",
    description: "Regenerate the last assistant response.",
    aliases: ["regenerate", "retry"],
    action: { kind: "client", run: (ctx) => ctx.regenerateLast() },
    source: "builtin",
  },
  {
    name: "settings",
    description: "Open chat settings (CLI and reasoning effort).",
    action: { kind: "client", run: (ctx) => ctx.openSettings() },
    source: "builtin",
  },
  {
    name: "summarize",
    description: "Ask the agent to summarize the conversation so far.",
    action: {
      kind: "send-as-message",
      replaceWith:
        "Please give me a concise summary of our conversation so far — key topics, decisions, and any open questions.",
    },
    source: "builtin",
  },
  {
    name: "explain",
    description: "Ask the agent to explain its last response in simpler terms.",
    action: {
      kind: "send-as-message",
      replaceWith:
        "Explain your last response again, in simpler terms — assume I don't have technical background.",
    },
    source: "builtin",
  },
];

export function mergeWithUserCommands(userRecords: UserSlashCommandRecord[]): SlashCommand[] {
  const overridesByName = new Map<string, UserSlashCommandRecord>();
  const customs: SlashCommand[] = [];

  for (const r of userRecords) {
    if (r.prompt === null) {
      overridesByName.set(r.name, r);
    } else if (r.is_enabled) {
      customs.push({
        name: r.name,
        description: previewPrompt(r.prompt),
        action: { kind: "send-as-message", replaceWith: r.prompt },
        source: "custom",
      });
    }
  }

  const builtins = BUILTIN_COMMANDS.filter((c) => {
    const ovr = overridesByName.get(c.name);
    return ovr ? ovr.is_enabled : true;
  });

  return [...builtins, ...customs];
}

function previewPrompt(prompt: string): string {
  const oneLine = prompt.replace(/\s+/g, " ").trim();
  return oneLine.length > 80 ? oneLine.slice(0, 77) + "…" : oneLine;
}

export function searchCommands(commands: SlashCommand[], query: string): SlashCommand[] {
  const q = query.toLowerCase().replace(/^\/+/, "");
  if (!q) return commands;
  const prefix = commands.filter((c) =>
    [c.name, ...(c.aliases ?? [])].some((s) => s.startsWith(q)),
  );
  if (prefix.length > 0) return prefix;
  return commands.filter(
    (c) =>
      c.name.includes(q) ||
      c.aliases?.some((a) => a.includes(q)) ||
      c.description.toLowerCase().includes(q),
  );
}
