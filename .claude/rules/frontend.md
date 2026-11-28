---
description: Frontend conventions for Next.js
globs: ["frontend/**/*.ts", "frontend/**/*.tsx", "frontend/**/*.css", "frontend/**/README.md"]
---

# Frontend Conventions

## Stack

- Next.js 15 with App Router
- TypeScript strict mode
- Tailwind CSS for styling
- TanStack Query for client-side server state
- i18n support built-in

## Structure

| Layer | Responsibility |
| --- | --- |
| [`src/app`](../../frontend/src/app/README.md) | App Router pages and layouts, providers, and server-side route handlers |
| [`src/components`](../../frontend/src/components/README.md) | UI rendering, user interaction, and feature composition |
| [`src/domain`](../../frontend/src/domain/README.md) | Feature hooks that use TanStack Query to call API functions and own server state |
| [`src/api`](../../frontend/src/api/README.md) | Endpoint requests that return the API response in its original shape |
| [`src/hooks`](../../frontend/src/hooks/README.md) | Reusable hooks for interaction and lifecycle |
| [`src/lib`](../../frontend/src/lib/README.md) | Shared transport, utilities, and cross-feature contracts |
| [`src/stores`](../../frontend/src/stores/README.md) | Shared client state and local persistence |
| [`src/types`](../../frontend/src/types/README.md) | TypeScript contracts shared by multiple layers |

## Data access

- For new or migrated browser HTTP flows, pages and components call domain hooks. Domain hooks call `src/api` functions through `useQuery` and `useMutation` and own query keys, invalidation, caching and feature-specific response mapping. Reuse existing keys when moving an endpoint.
- Put endpoint URLs, HTTP methods, parameters and request bodies in `src/api`. Reuse the shared transport and return the parsed success body with its original fields and nesting. Keep list envelopes, null values and transport errors intact.
- Keep transient UI state and reusable interaction hooks in the UI layers. Keep Next.js route handlers and their server-side authentication and proxy calls in `src/app/api` and `src/lib/server-api.ts`. Reuse dedicated file, stream or desktop transports where the protocol requires them.
- Follow the boundary for new endpoints and when moving existing calls. The layer READMEs describe current call sites that still use older paths.

## Comments and specifications

- Follow the [shared comment rule](../../AGENTS.md#code-comments). Use short comments or JSDoc only for constraints that names and types cannot explain. Remove redundant prose and commented-out code from edited blocks.
- Record current behavior, inputs and outputs, dependencies, and important exceptions in the owning layer's `README.md`. Update it when the behavior or boundary changes and link to the relevant product spec for user-facing details.
- Preserve license notices, generated markers, and directives required by the compiler, linter, or build. Remove an obsolete directive when the underlying need is removed.

## Conventions

- Use `"use client"` directive only when component needs client-side interactivity
- Prefer Server Components by default
- Keep components small and focused — extract when a component exceeds ~100 lines
