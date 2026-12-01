# pooka — Frontend

Next.js 15 (App Router) + React 19 + TypeScript + Tailwind CSS, with the AI chat
interface, auth, and dashboard for **pooka**.

## Prerequisites

- [Bun](https://bun.sh) (recommended) or Node.js 18+
- The backend running at `http://127.0.0.1:8000` (see the project root `README.md` — `make run`)

## Getting Started

```bash
bun install        # install dependencies
bun dev            # start the dev server on http://127.0.0.1:3000
```

Or run it in Docker from the project root: `make dev-frontend`.

Next.js serves images at their original URLs. Its standalone build excludes
Sharp and libvips, which are optional dependencies of Next.js.

## Environment

Copy `.env.example` to `.env.local` and adjust as needed:

| Variable | Read by | Description |
|----------|---------|-------------|
| `BACKEND_URL` | server | Backend HTTP base URL used by the route handlers in `src/app/api/*` |
| `COOKIE_SECURE` | server | `Secure` flag on the auth cookies. Unset follows `NODE_ENV`; set `false` only for a local production build over HTTP on loopback |
| `NEXT_PUBLIC_WS_URL` | browser | WebSocket origin for scripted demo chat (`ws://127.0.0.1:8000` by default) |
| `NEXT_PUBLIC_API_URL` | browser | Public API URL (OAuth redirects, links to the API docs) |
| `NEXT_PUBLIC_SITE_URL` | browser | Canonical site origin for SEO metadata, OG tags, `sitemap.xml` |

The UI and API use these settings on different sides of the connection.

- **`NEXT_PUBLIC_*` is inlined into the browser bundle at build time.** Setting one
  at runtime does nothing — you have to set it before `bun run build`, which in
  Docker means a `build:` arg (see `docker-compose.frontend.yml`) followed by a
  rebuild. Everything else in the table is read at runtime.
- **`NEXT_PUBLIC_*` values must be reachable from the browser**, so never a Docker
  service name. `BACKEND_URL` is the opposite: it is resolved inside the
  container, so a service name is exactly right there.

The demo WebSocket is enabled with `AI_MODEL=demo` in a local or development backend. The Electron bridge supplies the backend loopback port, and the WebKit candidate supplies its own loopback WebSocket origin. [Demo settings](../docs/specs/protected-runtime.md) · [Desktop execution](../docs/specs/desktop-runtime.md)

## Scripts

```bash
bun dev              # dev server (hot reload)
bun run build        # production build
bun run start        # serve the production build
bun run lint         # ESLint
bun run lint:fix     # ESLint with autofix
bun run format       # Prettier
bun run type-check   # tsc --noEmit
bun run test:e2e     # Playwright end-to-end tests
```

## Project Structure

New and migrated browser HTTP flows pass from a page or component through a domain hook and an API function to a Next.js route handler. Each layer README describes the code that currently runs there.

| Layer | Responsibility |
| --- | --- |
| [app](src/app/README.md) | App Router pages, providers, and server routes |
| [components](src/components/README.md) | Feature UI and reusable components |
| [domain](src/domain/README.md) | TanStack Query hooks for server data |
| [api](src/api/README.md) | Requests that preserve the API response shape |
| [hooks](src/hooks/README.md) | Reusable interaction and lifecycle hooks |
| [lib](src/lib/README.md) | Shared transport, helpers, and cross-feature contracts |
| [stores](src/stores/README.md) | Shared client state and persistence |
| [types](src/types/README.md) | Shared TypeScript contracts |

Read the [frontend rules](../.claude/rules/frontend.md) before changing a data path or documenting its behavior.

## Design system

The [design system specification](../docs/specs/design-system.md) defines the desktop workspace patterns and controls. Run the frontend in development and open `/dev/components#workspace` for the workspace reference and `/dev/components#flow` for the window-size prototype of widgets, panels and text sizes.

## Internationalization

Localized pages live under `src/app/[locale]`. `src/i18n.ts` loads the corresponding catalog from `messages/`, and `src/lib/workspace-locale.ts` defines English and Korean as the supported locales.

## Local production build

```bash
bun run build
COOKIE_SECURE=false bun run start
```

The UI listens only on loopback. See the [local operation guide](../docs/deploy.md).
