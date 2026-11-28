"use client";

import { useWorkspaceText } from "@/lib/workspace-copy";
import { useState } from "react";
import { CalendarClock, FileSpreadsheet, Files, Globe2, MessageSquare, Plus, Search, Workflow } from "lucide-react";

import { Button } from "@/components/ui/button";
import { APP_NAME } from "@/lib/constants";
import { cn } from "@/lib/utils";
import type { PrototypeRoom } from "./prototype-data";

const roomIcons = { office: FileSpreadsheet, contract: Files, web: Globe2, chat: MessageSquare };

export function RoomSidebar({
  rooms,
  activeId,
  onSelect,
  onCreate,
}: {
  rooms: PrototypeRoom[];
  activeId: string;
  onSelect: (id: string) => void;
  onCreate: () => void;
}) {
  const ui = useWorkspaceText();
  const [query, setQuery] = useState("");
  const matching = rooms.filter((room) => room.title.toLowerCase().includes(query.trim().toLowerCase()));

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex h-[65px] shrink-0 items-center gap-3 border-b border-[#2b3038] px-[18px]">
        <span className="grid size-8 place-items-center rounded-[9px] border border-[#476d5d] bg-[#284238] text-[#a3e8c4]">
          <Workflow aria-hidden="true" className="size-[17px]" strokeWidth={2.1} />
        </span>
        <span className="text-[15px] font-semibold tracking-[-0.025em] text-[#f1f4f8]">{APP_NAME}</span>
      </div>

      <div className="space-y-2 px-3.5 pt-[18px]">
        <Button
          variant="outline"
          className="h-9 w-full justify-start gap-2.5 border-[#39414a] bg-[#232830] px-3 text-[13px] text-[#e8ecf2] hover:bg-[#2c333d] hover:text-white"
          onClick={onCreate}
        >
          <Plus aria-hidden="true" className="text-[#8ee0b9]" />{ui("새 대화")}
        </Button>
        <label className="flex h-9 items-center gap-2.5 rounded-md px-3 text-[#a4adbb] focus-within:bg-[#20252c]">
          <Search aria-hidden="true" className="size-4 shrink-0" />
          <input
            type="search"
            aria-label={ui("대화 검색")}
            placeholder={ui("대화 검색")}
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            className="w-full min-w-0 bg-transparent text-[13px] text-[#e8ecf2] outline-none placeholder:text-[#9da7b5]"
          />
        </label>
      </div>

      <nav aria-label={ui("채팅방")} className="mt-6 min-h-0 flex-1 overflow-y-auto px-3.5">
        <h2 className="mb-2 px-2.5 text-[11px] font-semibold tracking-[0.04em] text-[#9ca7b5]">{ui("채팅방")}</h2>
        <div className="space-y-1">
          {matching.map((room) => {
            const Icon = roomIcons[room.icon];
            const active = room.id === activeId;
            return (
              <button
                key={room.id}
                type="button"
                aria-current={active ? "page" : undefined}
                onClick={() => onSelect(room.id)}
                className={cn(
                  "group flex h-[39px] w-full min-w-0 items-center gap-2.5 rounded-md border px-2.5 text-left text-[13px] transition-colors focus-visible:outline-2 focus-visible:outline-[#8ee0b9]",
                  active
                    ? "border-[#3b534b] bg-[#28352f] font-medium text-[#eef8f2]"
                    : "border-transparent text-[#b8c1ce] hover:bg-[#242a32] hover:text-white",
                )}
              >
                <Icon aria-hidden="true" className={cn("size-4 shrink-0", active ? "text-[#8ee0b9]" : "text-[#909cab]")} />
                <span className="flex-1 truncate">{room.title}</span>
                {room.schedule.enabled && <CalendarClock aria-label={ui("예약 활성")} className="size-3.5 shrink-0 text-[#9ed4ba]" />}
              </button>
            );
          })}
          {matching.length === 0 && <p className="px-2.5 py-1.5 text-xs text-[#a4adbb]">{ui("일치하는 대화가 없습니다.")}</p>}
        </div>
      </nav>

      <footer className="mt-auto flex items-center gap-2.5 border-t border-[#2b3038] px-[17px] py-[13px]">
        <span aria-hidden="true" className="grid size-7 place-items-center rounded-full bg-[#303c52] text-[10px] font-semibold text-[#c6d7f6]">
          {APP_NAME.charAt(0)}
        </span>
        <div className="min-w-0">
          <p className="truncate text-[12px] font-medium text-[#e8ecf2]">{ui("내 작업공간")}</p>
          <p className="text-[10px] text-[#a4adbb]">{ui("로컬 프로토타입")}</p>
        </div>
      </footer>
    </div>
  );
}
