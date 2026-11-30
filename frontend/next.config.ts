import withBundleAnalyzer from "@next/bundle-analyzer";
import type { NextConfig } from "next";
import { PHASE_DEVELOPMENT_SERVER } from "next/constants";
import createNextIntlPlugin from "next-intl/plugin";

const withNextIntl = createNextIntlPlugin("./src/i18n.ts");

// Bundle analyzer — only active when ANALYZE=true (e.g. `bun run analyze`).
const withAnalyzer = withBundleAnalyzer({
  enabled: process.env.ANALYZE === "true",
});

// Content Security Policy directives
const _frameAncestors = "frame-ancestors 'none';";

const ContentSecurityPolicy = `
  default-src 'self';
  script-src 'self' 'unsafe-eval' 'unsafe-inline';
  style-src 'self' 'unsafe-inline';
  img-src 'self' blob: data: https:;
  font-src 'self' data:;
  connect-src 'self' ws: wss: http://127.0.0.1:* http://localhost:* https://localhost:*;
  ${_frameAncestors}
  base-uri 'self';
  form-action 'self';
`
  .replace(/\n/g, " ")
  .trim();

const securityHeaders = [
  {
    key: "Content-Security-Policy",
    value: ContentSecurityPolicy,
  },
  {
    key: "X-Content-Type-Options",
    value: "nosniff",
  },
  {
    key: "X-Frame-Options",
    value: "DENY",
  },
  {
    key: "X-XSS-Protection",
    value: "1; mode=block",
  },
  {
    key: "Referrer-Policy",
    value: "strict-origin-when-cross-origin",
  },
  {
    key: "Permissions-Policy",
    value: "camera=(), microphone=(), geolocation=()",
  },
];

const nextConfig: NextConfig = {
  output: "standalone",
  images: { unoptimized: true },
  outputFileTracingExcludes: {
    "**": ["**/node_modules/sharp/**", "**/node_modules/@img/sharp-*/**"],
  },

  // Relative destinations keep the packaged loopback origin and port intact.
  async redirects() {
    return [{ source: "/en/:path*", destination: "/:path*", permanent: false }];
  },
  async rewrites() {
    return { beforeFiles: [
      { source: "/", destination: "/en" },
      { source: "/:path((?!(?:en|ko|api|_next|static|prototype|dev/(?:components|eval)|icon|apple-icon|opengraph-image|twitter-image|manifest|robots|sitemap)(?:/|$))[^.]+)", destination: "/en/:path" },
    ], afterFiles: [], fallback: [] };
  },

  // Security headers
  async headers() {
    return [
      {
        source: "/(.*)",
        headers: securityHeaders,
      },
      // Relax framing for the file endpoint so the chat preview panel can
      // embed PDFs/HTML in an iframe from the same origin. Listed AFTER the
      // catch-all so its values win for matching headers.
      // Document previews (OfficeDocument A2UI component) are framed by the
      // app; the route itself sets the sandboxing CSP from the backend.
      {
        source: "/api/conversations/:id/workspace/:name/preview",
        headers: [
          { key: "X-Frame-Options", value: "SAMEORIGIN" },
          {
            key: "Content-Security-Policy",
            value:
              "sandbox allow-scripts; default-src 'none'; " +
              "script-src 'unsafe-inline'; " +
              "style-src 'unsafe-inline'; " +
              "font-src data:; " +
              "img-src data: blob:; media-src data: blob:; connect-src 'none'; form-action 'none'; " +
              "base-uri 'none'; frame-ancestors 'self'",
          },
        ],
      },
      {
        source: "/api/conversations/:id/workspace/:name",
        headers: [
          { key: "X-Frame-Options", value: "SAMEORIGIN" },
          { key: "Content-Security-Policy", value: "frame-ancestors 'self'" },
        ],
      },
      {
        source: "/api/files/:path*",
        headers: [
          { key: "X-Frame-Options", value: "SAMEORIGIN" },
          { key: "Content-Security-Policy", value: "frame-ancestors 'self'" },
        ],
      },
    ];
  },

  // Environment variables available on the server side only
  serverRuntimeConfig: {
    apiUrl: process.env.BACKEND_URL || "http://127.0.0.1:8000",
  },

  // Environment variables available on both server and client
  publicRuntimeConfig: {
    appName: "pooka",
  },
};
export default (phase: string) =>
  withAnalyzer(withNextIntl({
    ...nextConfig,
    // The evaluation routes use these suffixes so production never compiles them.
    pageExtensions: phase === PHASE_DEVELOPMENT_SERVER
      ? ["dev.tsx", "dev.ts", "tsx", "ts", "jsx", "js"]
      : ["tsx", "ts", "jsx", "js"],
  }));
