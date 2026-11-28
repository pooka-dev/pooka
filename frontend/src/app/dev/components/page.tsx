import type { Metadata } from "next";
import { notFound } from "next/navigation";

import { DesignGallery } from "@/components/design-gallery/design-gallery";
import "@/components/design-gallery/gallery.css";

export const metadata: Metadata = {
  title: "Design system",
  robots: { index: false, follow: false },
};

export default function ComponentGalleryPage() {
  if (process.env.NODE_ENV !== "development") notFound();
  return <DesignGallery />;
}
