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
| `NEXT_PUBLIC_WS_URL` | browser | Backend WebSocket origin for the chat stream (`ws://127.0.0.1:8000` by default) |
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

```
src/
├── app/            # Next.js App Router — locale-prefixed routes ([locale]/…)
├── components/     # React components (chat, auth, dashboard, marketing, ui, …)
├── hooks/          # useChat, useWebSocket, and friends
├── lib/            # API clients, query keys, helpers
├── stores/         # Zustand state
├── types/          # Shared TypeScript types
├── i18n.ts         # next-intl configuration
└── middleware.ts   # locale routing + auth guards
```

## Internationalization

Routes are locale-prefixed (`/{locale}/…`) via [next-intl](https://next-intl-docs.vercel.app/).
Add a locale by extending `i18n.ts` and providing its message catalog.

## Local production build

```bash
bun run build
COOKIE_SECURE=false bun run start
```

The UI listens only on loopback. See the [local operation guide](../docs/deploy.md).
