"use client";

/**
 * Adapted from Kibo UI Banner (MIT, see ../LICENSE): https://www.kibo-ui.com/components/banner
 * pooka changes: muted surface with status tones instead of the black primary fill, local
 * controllable state, 32px action and 28px close button, Korean default label, status role.
 */
import { useWorkspaceText } from "@/lib/workspace-copy";
import { type LucideIcon, X } from "lucide-react";
import {
  type ComponentProps,
  createContext,
  type HTMLAttributes,
  type MouseEventHandler,
  useContext,
} from "react";

import { Button } from "@/components/ui/button";
import { useControllableState } from "@/hooks/use-controllable-state";
import type { ScheduleTone } from "@/lib/schedule/status";
import { cn } from "@/lib/utils";

const BannerContext = createContext<{ setShow: (show: boolean) => void }>({
  setShow: () => {},
});

const toneClasses: Record<ScheduleTone, string> = {
  neutral: "bg-muted text-foreground",
  warning:
    "bg-[color-mix(in_oklab,var(--color-status-warning)_10%,var(--color-card))] text-foreground",
  danger:
    "bg-[color-mix(in_oklab,var(--color-status-danger)_8%,var(--color-card))] text-foreground",
  success:
    "bg-[color-mix(in_oklab,var(--color-status-success)_9%,var(--color-card))] text-foreground",
};

export type BannerProps = HTMLAttributes<HTMLDivElement> & {
  tone?: ScheduleTone;
  visible?: boolean;
  defaultVisible?: boolean;
  onClose?: () => void;
  /** Rounded inside a panel; flush when it spans the window. */
  inset?: boolean;
};

export const Banner = ({
  tone = "neutral",
  visible,
  defaultVisible = true,
  onClose,
  inset = false,
  className,
  children,
  role = "status",
  ...props
}: BannerProps) => {
  const [show, setShow] = useControllableState({
    prop: visible,
    defaultProp: defaultVisible,
    onChange: (next) => {
      if (!next) onClose?.();
    },
  });

  if (!show) return null;

  return (
    <BannerContext.Provider value={{ setShow }}>
      <div
        role={role}
        data-tone={tone}
        className={cn(
          "flex w-full flex-wrap items-center gap-x-3 gap-y-2 px-3 py-2",
          inset && "rounded-lg",
          toneClasses[tone],
          className,
        )}
        {...props}
      >
        {children}
      </div>
    </BannerContext.Provider>
  );
};

export type BannerIconProps = HTMLAttributes<HTMLSpanElement> & {
  icon: LucideIcon;
  tone?: ScheduleTone;
};

export const BannerIcon = ({
  icon: Icon,
  tone = "neutral",
  className,
  ...props
}: BannerIconProps) => (
  <span
    aria-hidden
    className={cn(
      "inline-flex shrink-0",
      tone === "warning" && "text-status-warning",
      tone === "danger" && "text-status-danger",
      tone === "success" && "text-status-success",
      tone === "neutral" && "text-muted-foreground",
      className,
    )}
    {...props}
  >
    <Icon size={16} />
  </span>
);

export type BannerTitleProps = HTMLAttributes<HTMLParagraphElement>;

export const BannerTitle = ({ className, ...props }: BannerTitleProps) => (
  <p className={cn("min-w-0 flex-1 text-sm leading-5 text-pretty", className)} {...props} />
);

export type BannerActionProps = ComponentProps<typeof Button>;

export const BannerAction = ({
  variant = "outline",
  size = "sm",
  className,
  ...props
}: BannerActionProps) => (
  <Button
    variant={variant}
    size={size}
    className={cn(
      "border-border h-auto min-h-8 max-w-full shrink-0 text-sm wrap-anywhere whitespace-normal",
      className,
    )}
    {...props}
  />
);

export type BannerCloseProps = ComponentProps<typeof Button>;

export const BannerClose = ({
  onClick,
  className,
  "aria-label": ariaLabel,
  ...props
}: BannerCloseProps) => {
  const ui = useWorkspaceText();
  const { setShow } = useContext(BannerContext);
  const handleClick: MouseEventHandler<HTMLButtonElement> = (event) => {
    setShow(false);
    onClick?.(event);
  };

  return (
    <Button
      variant="ghost"
      size="icon-sm"
      aria-label={ariaLabel ?? ui("알림 닫기")}
      className={cn("shrink-0", className)}
      onClick={handleClick}
      {...props}
    >
      <X aria-hidden />
    </Button>
  );
};
