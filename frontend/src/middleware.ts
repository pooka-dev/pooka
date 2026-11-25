import { NextRequest, NextResponse } from "next/server";
import { defaultLocale } from "./i18n";

// Relative rewrites in next.config map these paths to the app-router locale tree.
export default function middleware(request: NextRequest) {
  const headers = new Headers(request.headers);
  headers.set("X-NEXT-INTL-LOCALE", defaultLocale);
  return NextResponse.next({ request: { headers } });
}

export const config = {
  matcher: [
    // Match all pathnames except for:
    // - /api (API routes)
    // - /_next (Next.js internals)
    // - /static (inside /public)
    // - /_vercel (Vercel internals)
    // - /prototype (standalone Korean workbench mockup)
    // - All root files like favicon.ico, robots.txt, etc.
    // - App-router metadata convention routes (icon, apple-icon, opengraph-image,
    //   twitter-image, manifest.*, robots, sitemap) — these are dotless URLs
    //   that Next.js generates from src/app/{icon,apple-icon,…}.tsx and would
    //   otherwise be redirected to /{locale}/icon → 404.
    "/((?!api|_next|_vercel|static|prototype$|icon$|apple-icon$|opengraph-image$|twitter-image$|manifest|robots$|sitemap$|.*\\..*).*)",
  ],
};
