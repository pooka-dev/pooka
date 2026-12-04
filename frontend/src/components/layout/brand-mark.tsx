import { BRAND_MARK } from "@/lib/brand-mark";
import { cn } from "@/lib/utils";

/** Decorative pooka mark. globals.css follows the app theme and swaps in a one-color mark for high contrast. */
export function BrandMark({ className }: { className?: string }) {
  return (
    <svg viewBox={BRAND_MARK.viewBox} aria-hidden="true" focusable="false" className={cn("brand-mark size-4 shrink-0", className)}>
      <g data-brand-mark="color" stroke={BRAND_MARK.outline} strokeLinejoin="round">
        <path d={BRAND_MARK.body} fill={BRAND_MARK.bodyFill} strokeWidth={BRAND_MARK.bodyStroke} />
        <path d={BRAND_MARK.visor} className="brand-mark-visor" strokeWidth={BRAND_MARK.visorStroke} />
      </g>
      <path data-brand-mark="contrast" fillRule="evenodd" d={`${BRAND_MARK.body} ${BRAND_MARK.visor}`} />
    </svg>
  );
}
