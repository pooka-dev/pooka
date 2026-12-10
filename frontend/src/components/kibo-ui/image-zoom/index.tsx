"use client";

/**
 * Adapted from Kibo UI Image Zoom (MIT, see ../LICENSE): https://www.kibo-ui.com/components/image-zoom
 * pooka changes: 32px zoom buttons with Korean names, an opaque card backdrop without blur, and
 * a 0.01ms modal image transition (visually instant while still emitting transitionend so
 * react-medium-image-zoom never stalls in UNLOADING under normal OS motion settings).
 */
import Zoom, { type UncontrolledProps } from "react-medium-image-zoom";

import { useWorkspaceText } from "@/lib/workspace-copy";
import { cn } from "@/lib/utils";

export type ImageZoomProps = UncontrolledProps & { className?: string };

// Class names stay literal so Tailwind can find them in the source.
export function ImageZoom({ className, ...props }: ImageZoomProps) {
  const ui = useWorkspaceText();
  return (
  <div
    className={cn(
      "relative",
      "[&_[data-rmiz-ghost]]:pointer-events-none [&_[data-rmiz-ghost]]:absolute",
      "[&_[data-rmiz-btn-zoom]]:bg-foreground/80 [&_[data-rmiz-btn-zoom]]:text-background [&_[data-rmiz-btn-zoom]]:m-0 [&_[data-rmiz-btn-zoom]]:size-8 [&_[data-rmiz-btn-zoom]]:appearance-none [&_[data-rmiz-btn-zoom]]:rounded-md [&_[data-rmiz-btn-zoom]]:border-none [&_[data-rmiz-btn-zoom]]:p-1.5",
      "[&_[data-rmiz-btn-zoom]]:absolute [&_[data-rmiz-btn-zoom]]:top-2 [&_[data-rmiz-btn-zoom]]:right-2 [&_[data-rmiz-btn-zoom]]:cursor-zoom-in",
      '[&_[data-rmiz-content="found"]_[role="img"]]:cursor-zoom-in [&_[data-rmiz-content="found"]_img]:cursor-zoom-in',
      className,
    )}
  >
    <Zoom
      a11yNameButtonZoom={ui("스크린샷 확대")}
      a11yNameButtonUnzoom={ui("확대 닫기")}
      zoomMargin={24}
      classDialog={cn(
        "[&::backdrop]:hidden",
        "[&[open]]:fixed [&[open]]:m-0 [&[open]]:h-dvh [&[open]]:max-h-none [&[open]]:w-dvw [&[open]]:max-w-none [&[open]]:overflow-hidden [&[open]]:border-0 [&[open]]:bg-transparent [&[open]]:p-0",
        "[&_[data-rmiz-modal-overlay]]:absolute [&_[data-rmiz-modal-overlay]]:inset-0",
        '[&_[data-rmiz-modal-overlay="visible"]]:bg-background/95',
        "[&_[data-rmiz-modal-content]]:relative [&_[data-rmiz-modal-content]]:size-full",
        "[&_[data-rmiz-modal-img]]:absolute [&_[data-rmiz-modal-img]]:origin-top-left [&_[data-rmiz-modal-img]]:cursor-zoom-out [&_[data-rmiz-modal-img]]:[transition:transform_0.01ms]",
        "[&_[data-rmiz-btn-unzoom]]:absolute [&_[data-rmiz-btn-unzoom]]:top-4 [&_[data-rmiz-btn-unzoom]]:right-4 [&_[data-rmiz-btn-unzoom]]:z-[1] [&_[data-rmiz-btn-unzoom]]:size-8 [&_[data-rmiz-btn-unzoom]]:rounded-md [&_[data-rmiz-btn-unzoom]]:bg-foreground/80 [&_[data-rmiz-btn-unzoom]]:p-1.5 [&_[data-rmiz-btn-unzoom]]:text-background [&_[data-rmiz-btn-unzoom]]:cursor-zoom-out",
      )}
      {...props}
    />
  </div>
  );
}
