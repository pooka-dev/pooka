import { getLocale } from "next-intl/server";
import { workspaceText } from "@/lib/workspace-text";
import { defaultLocale, isLocale } from "@/lib/workspace-locale";
import Link from "next/link";

import { Button } from "@/components/ui/button";
import { NotFoundBackButton } from "@/components/layout/not-found-back-button";
import { ROUTES } from "@/lib/constants";

export default async function NotFound() {
  const detected = await getLocale();
  const locale = isLocale(detected) ? detected : defaultLocale;
  const ui = (key: string) => workspaceText(locale, key);
  return (
    <div className="bg-background flex min-h-screen flex-col items-center justify-center px-4 text-center">
      <p className="text-brand text-sm font-semibold tracking-wider uppercase">404</p>
      <h1 className="text-foreground mt-2 text-4xl font-bold tracking-tight sm:text-5xl">
        {ui("Page not found")}
      </h1>
      <p className="text-muted-foreground mt-4">
        {ui("The page was moved or no longer exists.")}
      </p>
      <div className="mt-8 flex flex-wrap items-center justify-center gap-3">
        <Button asChild>
          <Link href={ROUTES.HOME}>{ui("Go home")}</Link>
        </Button>
        <NotFoundBackButton label={ui("Go back")} />
        <Button variant="secondary" asChild>
          <Link href={ROUTES.DASHBOARD}>{ui("Dashboard")}</Link>
        </Button>
      </div>
    </div>
  );
}
