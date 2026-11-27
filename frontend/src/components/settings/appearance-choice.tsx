"use client";

import { useId } from "react";
import { Check } from "lucide-react";

export function AppearanceChoice<T extends string>({
  label,
  choices,
  current,
  text,
  onChange,
  disabled,
}: {
  label: string;
  choices: readonly T[];
  current: T;
  text: (choice: T) => string;
  onChange: (choice: T) => void;
  disabled: boolean;
}) {
  const name = useId();
  return (
    <fieldset className="min-w-0" disabled={disabled}>
      <legend className="text-body mb-1.5 font-medium">{label}</legend>
      <div className="border-border bg-muted flex flex-wrap gap-0.5 rounded-md border p-0.5">
        {choices.map((choice) => (
          <label key={choice} className="min-w-0 flex-auto cursor-pointer">
            <input
              className="peer sr-only"
              type="radio"
              name={name}
              value={choice}
              checked={current === choice}
              onChange={() => onChange(choice)}
            />
            <span
              data-selected={current === choice}
              className="text-body text-muted-foreground peer-focus-visible:outline-ring min-h-control flex items-center justify-center gap-1 rounded-sm px-2 py-1 peer-focus-visible:outline-2 peer-focus-visible:-outline-offset-2 peer-disabled:opacity-60 data-[selected=true]:bg-card data-[selected=true]:text-foreground data-[selected=true]:shadow-raised pointer-coarse:min-h-11"
            >
              {current === choice && <Check className="size-3.5 shrink-0" aria-hidden="true" />}
              {text(choice)}
            </span>
          </label>
        ))}
      </div>
    </fieldset>
  );
}
