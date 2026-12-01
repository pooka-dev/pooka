export type FlowMode = "wide" | "split" | "stacked" | "focus";
export type FlowArea = "head" | "rooms" | "chat" | "work" | "files" | "composer";

export interface FlowWindow {
  width: number;
  height: number;
  scale: number;
}

/** Proposed minimum widths at 100% UI scale; the prototype checks them before the product grid adopts them. */
export const flowMinimums = { rooms: 200, chat: 440, work: 360, files: 192 } as const;
const STACK_MIN_HEIGHT = 480;

const columns = {
  rooms: `minmax(${flowMinimums.rooms}px, 240px)`,
  chat: `minmax(${flowMinimums.chat}px, 1fr)`,
  work: `minmax(${flowMinimums.work}px, 0.9fr)`,
  files: `minmax(${flowMinimums.files}px, 232px)`,
};

export function flowViewport({ width, height, scale }: FlowWindow) {
  return { width: Math.round(width / scale), height: Math.round(height / scale) };
}

export function flowMode(window: FlowWindow): FlowMode {
  const { width, height } = flowViewport(window);
  const { rooms, chat, work, files } = flowMinimums;
  if (width >= rooms + chat + work + files) return "wide";
  if (width >= rooms + chat + work) return "split";
  return height >= STACK_MIN_HEIGHT ? "stacked" : "focus";
}

/**
 * Chat, composer and the open work panel keep their grid items across window and scale changes,
 * so the draft and scroll positions survive; drafts and review selections also live in the reducer.
 */
export function flowGrid(mode: FlowMode, { work, collapsed, files }: { work: boolean; collapsed: boolean; files: boolean }) {
  if (mode === "wide" || mode === "split") {
    const order: FlowArea[] = ["rooms", "chat", ...(work ? (["work"] as const) : []),
      ...(mode === "wide" && files ? (["files"] as const) : [])];
    const row = (center: FlowArea) => `"${order.map((area) => (area === "chat" ? center : area)).join(" ")}"`;
    return {
      gridTemplateColumns: order.map((area) => columns[area as keyof typeof columns]).join(" "),
      gridTemplateAreas: [row("head"), row("chat"), row("composer")].join(" "),
      gridTemplateRows: "auto minmax(0, 1fr) auto",
    };
  }
  const stackWork = mode === "stacked" && work;
  return {
    gridTemplateColumns: "minmax(0, 1fr)",
    gridTemplateAreas: ['"head"', '"rooms"', '"chat"', ...(stackWork ? ['"work"'] : []), '"composer"'].join(" "),
    gridTemplateRows: ["auto", "auto", stackWork && !collapsed ? "minmax(0, 2fr)" : "minmax(0, 1fr)",
      ...(stackWork ? [collapsed ? "auto" : "minmax(0, 3fr)"] : []), "auto"].join(" "),
  };
}

/** In focus mode chat and work share one cell; the inactive one stays mounted but hidden. */
export function flowPlacement(mode: FlowMode, front: "chat" | "work") {
  return {
    work: mode === "focus" ? "chat" : "work",
    filesDocked: mode === "wide",
    roomsDocked: mode === "wide" || mode === "split",
    chatHidden: mode === "focus" && front === "work",
    workHidden: mode === "focus" && front === "chat",
  };
}
