"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import { useCallback, useRef, useState } from "react";
import type { ExportedMessageRepository } from "@assistant-ui/react";
import { CalendarClock, ChevronRight, FileText, PanelLeft, PanelRight, ShieldCheck } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { cn } from "@/lib/utils";
import { createPrototypeRoom, initialRooms, type PrototypeRoom, type PrototypeSource } from "./prototype-data";
import { PrototypeThread } from "./prototype-thread";
import { RoomSidebar } from "./room-sidebar";
import { SchedulePanel, type PrototypeRun, type PrototypeSchedule } from "./schedule-panel";

const toolbarButton = "h-8 gap-1.5 border-[#38414b] bg-[#20262e] px-2.5 text-xs text-[#dce3ec] hover:bg-[#2d3540] hover:text-white focus-visible:ring-[#8ee0b9]";

function WorkspaceHeader({ room, scheduleOpen, onToggleSchedule, onOpenSchedules, onOpenRooms }: {
  room: PrototypeRoom;
  scheduleOpen: boolean;
  onToggleSchedule: () => void;
  onOpenSchedules: () => void;
  onOpenRooms: () => void;
}) {
  const ui = useWorkspaceText();
  return (
    <header className="flex h-[65px] shrink-0 items-center justify-between gap-3 border-b border-[#2d343d] bg-[#1b2026] px-4 sm:px-6">
      <div className="flex min-w-0 items-center gap-2.5">
        <Button variant="ghost" size="icon-sm" aria-label={ui("채팅방 목록")} className="-ml-1 text-[#aab5c3] hover:bg-[#2d3540] hover:text-white md:hidden" onClick={onOpenRooms}>
          <PanelLeft aria-hidden="true" />
        </Button>
        <span className="hidden shrink-0 text-[12px] text-[#9ba7b6] sm:inline">{ui("채팅방")}</span>
        <ChevronRight aria-hidden="true" className="hidden size-3.5 shrink-0 text-[#74808f] sm:block" />
        <span className="truncate text-[13px] font-semibold text-[#edf2f6]">{room.title}</span>
      </div>
      <div className="flex shrink-0 items-center gap-2.5">
        <span className="hidden items-center gap-1.5 text-[11px] text-[#b6c7bd] xl:flex">
          <ShieldCheck aria-hidden="true" className="size-3.5 text-[#8ee0b9]" />{ui("데모 모드")}
        </span>
        <Button variant="outline" className={cn(toolbarButton, "hidden lg:inline-flex")} aria-pressed={scheduleOpen} onClick={onToggleSchedule}>
          <PanelRight aria-hidden="true" />{ui("예약 패널")}
        </Button>
        <Button variant="outline" className={cn(toolbarButton, "lg:hidden")} onClick={onOpenSchedules}>
          <CalendarClock aria-hidden="true" />{ui("예약 패널")}
        </Button>
      </div>
    </header>
  );
}

function SourceDialog({ source, onClose }: { source: PrototypeSource | null; onClose: () => void }) {
  const ui = useWorkspaceText();
  return (
    <Dialog open={source !== null} onOpenChange={(open) => { if (!open) onClose(); }}>
      <DialogContent className="w-[calc(100%_-_32px)] rounded-xl border-[#37414d] bg-[#20252d] p-5 text-[#ecf1f6]">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2 text-base">
            <FileText aria-hidden="true" className="size-4 text-[#8ee0b9]" /> {source?.title ?? ui("원문")}
          </DialogTitle>
          <DialogDescription className="text-[#adb8c5]">{ui("{0} · 모의 원문", [source?.detail ?? ""])}</DialogDescription>
        </DialogHeader>
        <p className="rounded-lg border border-[#333d48] bg-[#191e25] p-4 text-sm leading-7 whitespace-pre-wrap text-[#dce4ed]">{source?.text}</p>
      </DialogContent>
    </Dialog>
  );
}

export function PrototypeWorkspace() {
  const ui = useWorkspaceText();
  const [rooms, setRooms] = useState<PrototypeRoom[]>(initialRooms);
  const [activeId, setActiveId] = useState("suppliers");
  const [scheduleOpen, setScheduleOpen] = useState(true);
  const [mobilePanel, setMobilePanel] = useState<"rooms" | "schedule" | null>(null);
  const [source, setSource] = useState<PrototypeSource | null>(null);
  const [approved, setApproved] = useState(false);
  const history = useRef(new Map<string, ExportedMessageRepository>());
  const room = rooms.find((item) => item.id === activeId) ?? initialRooms[0];

  const recordRun = useCallback((roomId: string, run: PrototypeRun) => {
    setRooms((previous) => previous.map((item) => item.id === roomId
      ? { ...item, runs: [run, ...item.runs.filter((existing) => existing.id !== run.id)] }
      : item));
  }, []);

  function selectRoom(id: string) {
    setActiveId(id);
    setMobilePanel(null);
    setSource(null);
  }

  function addRoom() {
    const newRoom = createPrototypeRoom(crypto.randomUUID());
    setRooms((previous) => [...previous, newRoom]);
    selectRoom(newRoom.id);
  }

  function updateSchedule(schedule: PrototypeSchedule) {
    setRooms((previous) => previous.map((item) => item.id === room.id ? { ...item, schedule } : item));
  }

  function openSource(id: string) {
    const selected = room.sources.find((item) => item.id === id);
    if (selected) {
      setMobilePanel(null);
      setSource(selected);
    }
  }

  const sidebar = <RoomSidebar rooms={rooms} activeId={room.id} onSelect={selectRoom} onCreate={addRoom} />;

  return (
    <PrototypeThread key={room.id} room={room} history={history.current} onRunChange={recordRun}>
      {({ running, runNow, thread: Thread }) => {
        const schedule = (
          <SchedulePanel
            key={room.id}
            title={room.title}
            schedule={room.schedule}
            onScheduleChange={updateSchedule}
            sources={room.sources}
            runs={room.runs}
            onRun={runNow}
            running={running}
            onOpenSource={openSource}
          />
        );

        return (
          <div
            className={cn(
              "theme-dark grid h-dvh min-h-0 grid-cols-1 overflow-hidden bg-[#191e24] text-[#edf2f6] selection:bg-[#47735d] selection:text-white md:grid-cols-[214px_minmax(0,1fr)]",
              scheduleOpen && "lg:grid-cols-[214px_minmax(0,1fr)_310px] xl:grid-cols-[228px_minmax(0,1fr)_326px]",
            )}
          >
            <aside className="hidden min-h-0 min-w-0 flex-col border-r border-[#2e353d] bg-[#1b2026] md:flex" aria-label={ui("채팅방 탐색")}>
              {sidebar}
            </aside>
            <main id="main" className="flex min-h-0 min-w-0 flex-col bg-[#1a2026]">
              <WorkspaceHeader room={room} scheduleOpen={scheduleOpen} onToggleSchedule={() => setScheduleOpen((open) => !open)} onOpenRooms={() => setMobilePanel("rooms")} onOpenSchedules={() => setMobilePanel("schedule")} />
              <Thread room={room} approved={approved} onApprove={() => setApproved(true)} onOpenSource={() => openSource("portal-notice")} />
            </main>
            {scheduleOpen && (
              <aside aria-label={ui("채팅방별 예약 설정")} className="hidden min-h-0 min-w-0 border-l border-[#2e353d] lg:flex">
                {schedule}
              </aside>
            )}

            <Dialog open={mobilePanel !== null} onOpenChange={(open) => { if (!open) setMobilePanel(null); }}>
              <DialogContent className={cn(
                "top-0 h-dvh w-[min(86vw,326px)] translate-x-0 translate-y-0 gap-0 overflow-hidden rounded-none border-[#333c46] bg-[#1b2026] p-0 text-[#edf2f6] sm:rounded-none",
                mobilePanel === "rooms" ? "left-0" : "right-0 left-auto",
              )}>
                <DialogTitle className="sr-only">{mobilePanel === "rooms" ? ui("채팅방 목록") : ui("예약 실행 패널")}</DialogTitle>
                <DialogDescription className="sr-only">{mobilePanel === "rooms" ? ui("채팅방을 선택하세요.") : ui("현재 채팅방의 예약과 실행 기록을 관리합니다.")}</DialogDescription>
                <div className="flex min-h-0 flex-col overflow-hidden">
                  {mobilePanel === "rooms" ? sidebar : schedule}
                </div>
              </DialogContent>
            </Dialog>
            <SourceDialog source={source} onClose={() => setSource(null)} />
          </div>
        );
      }}
    </PrototypeThread>
  );
}
