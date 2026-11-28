"use client";

/**
 * Adapted from Kibo UI Mini Calendar (MIT, see ../LICENSE): https://www.kibo-ui.com/components/mini-calendar
 * pooka changes: Korean date-fns locale, accessible day names and pressed state, local
 * controllable state instead of the Radix internal hook, 28px navigation and a per-day note slot
 * for occurrence counts from the schedule contract.
 */
import { useWorkspaceText } from "@/lib/workspace-copy";
import { addDays, format, isSameDay } from "date-fns";
import { enUS, ko } from "date-fns/locale";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { createContext, type HTMLAttributes, type ReactNode, useContext } from "react";

import { Button } from "@/components/ui/button";
import { useControllableState } from "@/hooks/use-controllable-state";
import { cn } from "@/lib/utils";

type MiniCalendarContextValue = {
  selectedDate: Date | undefined;
  onDateSelect: (date: Date) => void;
  startDate: Date;
  onNavigate: (direction: "prev" | "next") => void;
  days: number;
  today: Date;
};

const MiniCalendarContext = createContext<MiniCalendarContextValue | null>(null);

function useMiniCalendar() {
  const context = useContext(MiniCalendarContext);
  if (!context) throw new Error("MiniCalendar parts must be used within MiniCalendar");
  return context;
}

export type MiniCalendarProps = Omit<HTMLAttributes<HTMLDivElement>, "defaultValue"> & {
  value?: Date;
  defaultValue?: Date;
  onValueChange?: (date: Date | undefined) => void;
  startDate?: Date;
  defaultStartDate?: Date;
  onStartDateChange?: (date: Date) => void;
  days?: number;
  /** Fixed "today" for samples and tests; defaults to the current date. */
  today?: Date;
};

export const MiniCalendar = ({
  value,
  defaultValue,
  onValueChange,
  startDate,
  defaultStartDate,
  onStartDateChange,
  days = 5,
  today,
  className,
  children,
  ...props
}: MiniCalendarProps) => {
  const [selectedDate, setSelectedDate] = useControllableState<Date | undefined>({
    prop: value,
    defaultProp: defaultValue,
    onChange: onValueChange,
  });
  const [currentStart, setCurrentStart] = useControllableState<Date>({
    prop: startDate,
    defaultProp: defaultStartDate ?? new Date(),
    onChange: onStartDateChange,
  });

  return (
    <MiniCalendarContext.Provider
      value={{
        selectedDate,
        onDateSelect: setSelectedDate,
        startDate: currentStart,
        onNavigate: (direction) =>
          setCurrentStart(addDays(currentStart, direction === "next" ? days : -days)),
        days,
        today: today ?? new Date(),
      }}
    >
      <div
        role="group"
        className={cn(
          "bg-card inline-flex max-w-full items-center gap-1 overflow-x-auto rounded-lg border p-1",
          className,
        )}
        {...props}
      >
        {children}
      </div>
    </MiniCalendarContext.Provider>
  );
};

export type MiniCalendarNavigationProps = Omit<HTMLAttributes<HTMLButtonElement>, "children"> & {
  direction: "prev" | "next";
};

export const MiniCalendarNavigation = ({
  direction,
  onClick,
  ...props
}: MiniCalendarNavigationProps) => {
  const ui = useWorkspaceText();
  const { onNavigate, days } = useMiniCalendar();
  const Icon = direction === "prev" ? ChevronLeft : ChevronRight;
  return (
    <Button
      type="button"
      variant="ghost"
      size="icon-sm"
      aria-label={direction === "prev" ? ui("이전 {0}일", [days]) : ui("다음 {0}일", [days])}
      onClick={(event) => {
        onNavigate(direction);
        onClick?.(event);
      }}
      {...props}
    >
      <Icon aria-hidden />
    </Button>
  );
};

export type MiniCalendarDaysProps = Omit<HTMLAttributes<HTMLDivElement>, "children"> & {
  children: (date: Date) => ReactNode;
};

export const MiniCalendarDays = ({ className, children, ...props }: MiniCalendarDaysProps) => {
  const { startDate, days } = useMiniCalendar();
  return (
    <div className={cn("flex items-center gap-1", className)} {...props}>
      {Array.from({ length: days }, (_, index) => children(addDays(startDate, index)))}
    </div>
  );
};

export type MiniCalendarDayProps = Omit<HTMLAttributes<HTMLButtonElement>, "children"> & {
  date: Date;
  /** Short note under the date, e.g. the number of runs that need attention. */
  note?: ReactNode;
  /** Spoken after the date, e.g. "확인 필요 2건". */
  noteLabel?: string;
};

export const MiniCalendarDay = ({
  date,
  note,
  noteLabel,
  className,
  ...props
}: MiniCalendarDayProps) => {
  const ui = useWorkspaceText();
  const { selectedDate, onDateSelect, today: currentDay } = useMiniCalendar();
  const selected = Boolean(selectedDate && isSameDay(date, selectedDate));
  const today = isSameDay(date, currentDay);
  const locale = ui.locale === "ko" ? ko : enUS;
  const spoken = format(date, "PPPP", { locale });

  return (
    <button
      type="button"
      aria-pressed={selected}
      aria-label={[spoken, today ? ui("오늘") : null, noteLabel].filter(Boolean).join(", ")}
      onClick={() => onDateSelect(date)}
      className={cn(
        "text-foreground flex min-w-12 flex-col items-center gap-0 rounded-md px-2 py-1",
        "hover:bg-accent focus-visible:outline-ring focus-visible:outline-2 focus-visible:outline-offset-2",
        selected && "bg-primary text-primary-foreground hover:bg-primary",
        !selected && today && "bg-accent",
        className,
      )}
      {...props}
    >
      <span
        className={cn(
          "text-xs leading-4",
          selected ? "text-primary-foreground/80" : "text-muted-foreground",
        )}
      >
        {format(date, "EEE", { locale })}
      </span>
      <span className="text-sm leading-5 font-semibold tabular-nums">{format(date, "d")}</span>
      {note ? (
        <span className={cn("text-xs leading-4", selected && "[&_*]:text-primary-foreground")}>
          {note}
        </span>
      ) : null}
    </button>
  );
};
