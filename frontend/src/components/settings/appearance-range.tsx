"use client";

import { useId } from "react";

export function AppearanceRange({
  label, value, unit, min, max, step, onChange, disabled,
}: {
  label: string;
  value: number;
  unit: string;
  min: number;
  max: number;
  step: number;
  onChange: (value: number) => void;
  disabled: boolean;
}) {
  const id = useId();
  return (
    <div className="grid min-w-0 gap-1">
      <div className="text-body flex flex-wrap justify-between gap-2">
        <label htmlFor={id} className="font-medium">{label}</label>
        <output htmlFor={id} className="tabular-nums">{value}{unit}</output>
      </div>
      <input
        id={id}
        type="range"
        className="accent-primary focus-visible:outline-ring min-h-control w-full rounded-sm focus-visible:outline-2 focus-visible:outline-offset-2 pointer-coarse:min-h-11"
        min={min}
        max={max}
        step={step}
        value={value}
        aria-valuetext={`${value}${unit}`}
        disabled={disabled}
        onChange={(event) => onChange(event.currentTarget.valueAsNumber)}
      />
    </div>
  );
}
