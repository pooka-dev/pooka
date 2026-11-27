import type { Metadata } from "next";
import { cookies } from "next/headers";

import { WorkspaceLanguageProvider } from "@/components/layout/workspace-language-provider";
import { PrototypeWorkspace } from "@/components/prototype/prototype-workspace";
import { defaultLocale, isLocale, localeCookie } from "@/lib/workspace-locale";

async function getPrototypeLocale() {
  const preference = (await cookies()).get(localeCookie)?.value;
  return isLocale(preference) ? preference : defaultLocale;
}

export async function generateMetadata(): Promise<Metadata> {
  return {
    title: (await getPrototypeLocale()) === "ko" ? "프로토타입" : "Prototype",
    robots: { index: false, follow: false },
  };
}

export default async function PrototypePage() {
  return (
    <WorkspaceLanguageProvider initialLocale={await getPrototypeLocale()}>
      <PrototypeWorkspace />
    </WorkspaceLanguageProvider>
  );
}
