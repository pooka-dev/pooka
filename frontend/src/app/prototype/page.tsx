import type { Metadata } from "next";

import { PrototypeWorkspace } from "@/components/prototype/prototype-workspace";

export const metadata: Metadata = {
  title: "프로토타입",
  robots: { index: false, follow: false },
};

export default function PrototypePage() {
  return <PrototypeWorkspace />;
}
