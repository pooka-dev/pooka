"use client";

/**
 * Adapted from Kibo UI Choicebox (MIT, see ../LICENSE): https://www.kibo-ui.com/components/choicebox
 * pooka changes: built on the existing RadioGroup without the shadcn Field component; the whole
 * card is the label; the selected card gets a foreground border and a light halo.
 */
import {
  type ComponentProps,
  createContext,
  type HTMLAttributes,
  type ReactNode,
  useContext,
} from "react";

import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import { cn } from "@/lib/utils";

export type ChoiceboxProps = ComponentProps<typeof RadioGroup>;

export const Choicebox = ({ className, ...props }: ChoiceboxProps) => (
  <RadioGroup className={cn("grid w-full gap-2", className)} {...props} />
);

const ChoiceboxItemContext = createContext<{ value: string; id: string } | null>(null);

function useChoiceboxItem() {
  const context = useContext(ChoiceboxItemContext);
  if (!context) throw new Error("Choicebox parts must be used within ChoiceboxItem");
  return context;
}

export type ChoiceboxItemProps = {
  value: string;
  id: string;
  className?: string;
  children: ReactNode;
};

export const ChoiceboxItem = ({ value, id, className, children }: ChoiceboxItemProps) => (
  <ChoiceboxItemContext.Provider value={{ value, id }}>
    <label
      htmlFor={id}
      className={cn(
        "border-border bg-card flex cursor-pointer items-start gap-3 rounded-lg border p-3",
        "has-[[data-state=checked]]:border-foreground has-[[data-state=checked]]:shadow-[0_0_0_4px_rgb(11_11_11/0.05)]",
        "has-[:disabled]:cursor-not-allowed has-[:disabled]:opacity-60",
        className,
      )}
    >
      {children}
    </label>
  </ChoiceboxItemContext.Provider>
);

export type ChoiceboxItemHeaderProps = HTMLAttributes<HTMLDivElement>;

export const ChoiceboxItemHeader = ({ className, ...props }: ChoiceboxItemHeaderProps) => (
  <div className={cn("flex min-w-0 flex-1 flex-col gap-1", className)} {...props} />
);

export type ChoiceboxItemTitleProps = HTMLAttributes<HTMLSpanElement>;

export const ChoiceboxItemTitle = ({ className, ...props }: ChoiceboxItemTitleProps) => (
  <span className={cn("text-sm leading-5 font-medium", className)} {...props} />
);

export type ChoiceboxItemDescriptionProps = HTMLAttributes<HTMLSpanElement>;

export const ChoiceboxItemDescription = ({
  className,
  ...props
}: ChoiceboxItemDescriptionProps) => (
  <span
    className={cn("text-muted-foreground text-xs leading-4 text-pretty", className)}
    {...props}
  />
);

export type ChoiceboxIndicatorProps = Omit<ComponentProps<typeof RadioGroupItem>, "value" | "id">;

export const ChoiceboxIndicator = ({ className, ...props }: ChoiceboxIndicatorProps) => {
  const { value, id } = useChoiceboxItem();
  return <RadioGroupItem id={id} value={value} className={cn("mt-0.5", className)} {...props} />;
};
