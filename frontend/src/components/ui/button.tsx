import * as React from "react";
import { Slot } from "@radix-ui/react-slot";
import { cva, type VariantProps } from "class-variance-authority";
import { cn } from "@/lib/utils";

const buttonVariants = cva(
  // Design system v2: heights come from the control tokens and grow with text (min-height);
  // hover and press change instantly; focus is a 2px ring outline offset by 2px. Labels stay on
  // one line while there is room and wrap (between words first) only when the row runs out.
  "inline-flex items-center justify-center gap-2 rounded-md text-center text-sm leading-5 font-medium wrap-anywhere focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring disabled:pointer-events-none disabled:opacity-50 [&_svg]:pointer-events-none [&_svg]:size-4 [&_svg]:shrink-0",
  {
    variants: {
      variant: {
        default: "border border-action-border bg-action text-action-foreground hover:bg-action-hover",
        destructive: "bg-destructive text-destructive-foreground hover:bg-destructive/90",
        // Outline actions are named by their label, so they take the decorative border.
        outline: "border border-border bg-card hover:bg-accent hover:text-accent-foreground",
        secondary: "bg-secondary text-secondary-foreground hover:bg-secondary/80",
        ghost: "hover:bg-accent hover:text-accent-foreground",
        link: "text-link underline underline-offset-4 hover:no-underline",
      },
      size: {
        /** 28px: opens or assists inside rows, panel heads and the composer. */
        compact: "min-h-control-compact px-2 py-0.5 text-xs leading-4",
        /** 32px: standard control. `sm` is kept for existing call sites. */
        default: "min-h-control px-3 py-1",
        sm: "min-h-control px-3 py-1",
        /** 36px: send, approve, resume, delete and the one primary action on a screen. */
        decision: "min-h-control-decision px-4 py-1.5",
        lg: "min-h-control-decision px-4 py-1.5",
        icon: "size-control",
        "icon-sm": "size-control-compact [&_svg]:size-3.5",
        "icon-lg": "size-control-decision",
      },
    },
    defaultVariants: {
      variant: "default",
      size: "default",
    },
  },
);

export interface ButtonProps
  extends React.ButtonHTMLAttributes<HTMLButtonElement>, VariantProps<typeof buttonVariants> {
  asChild?: boolean;
}

const Button = React.forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant, size, asChild = false, ...props }, ref) => {
    const Comp = asChild ? Slot : "button";
    return (
      <Comp className={cn(buttonVariants({ variant, size, className }))} ref={ref} {...props} />
    );
  },
);
Button.displayName = "Button";

export { Button, buttonVariants };
