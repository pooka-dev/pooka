import { ImageResponse } from "next/og";

import { BRAND_MARK } from "@/lib/brand-mark";

export const size = { width: 180, height: 180 };
export const contentType = "image/png";
export const dynamic = "force-static";

export default function AppleIcon() {
  return new ImageResponse(
    <div
      style={{
        width: "100%",
        height: "100%",
        display: "flex",
        alignItems: "center",
        justifyContent: "center",
        background: "#0E0E0C",
      }}
    >
      <svg width={128} height={128} viewBox={BRAND_MARK.viewBox}>
        <path d={BRAND_MARK.body} fill={BRAND_MARK.bodyFill} stroke={BRAND_MARK.outline}
          strokeWidth={BRAND_MARK.bodyStroke} strokeLinejoin="round" />
        <path d={BRAND_MARK.visor} fill={BRAND_MARK.visorDark} stroke={BRAND_MARK.outline}
          strokeWidth={BRAND_MARK.visorStroke} strokeLinejoin="round" />
      </svg>
    </div>,
    { ...size },
  );
}
