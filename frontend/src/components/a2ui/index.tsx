"use client";

import dynamic from "next/dynamic";

export { A2uiHostProvider, useA2uiHost, type A2uiHostValue } from "./a2ui-context";

/** Client-only A2UI renderer (the basic catalog uses custom elements). */
export const A2uiSurfaces = dynamic(() => import("./a2ui-surfaces"), {
  ssr: false,
  loading: () => <div className="bg-muted/50 h-16 animate-pulse rounded-xl" aria-hidden="true" />,
});
