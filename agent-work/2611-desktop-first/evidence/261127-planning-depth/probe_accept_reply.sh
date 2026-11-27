#!/bin/sh
# From the repository root: sh agent-work/2611-desktop-first/evidence/261127-planning-depth/probe_accept_reply.sh frontend
# Exit 0 reproduces the historical observation recorded in the JSX case.
set -eu
frontend=$(cd "${1:?Pass the frontend directory with node_modules installed}" && pwd -P)
probe_dir=$(cd "$(dirname "$0")" && pwd -P)
scratch=$(mktemp -d "${TMPDIR:-/tmp}/pooka-accept-reply.XXXXXX")
trap 'rm -rf "$scratch"' EXIT
ln -s "$frontend/node_modules" "$scratch/node_modules"
cp "$probe_dir/probe_accept_reply.tsx" "$scratch/reply.test.tsx"
cat > "$scratch/vitest.config.mts" <<'VITEST'
import { resolve } from "node:path";
import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";
const frontend = process.env.PROBE_FRONTEND!;
export default defineConfig({
  cacheDir: resolve("vite-cache"),
  server: { fs: { allow: [process.cwd(), frontend] } },
  plugins: [react()],
  resolve: { alias: { "@": resolve(frontend, "src") } },
  test: {
    cache: false,
    environment: "jsdom",
    globals: true,
    setupFiles: [resolve(frontend, "vitest.setup.ts")],
    include: ["reply.test.tsx"],
  },
});
VITEST
cd "$scratch"
PROBE_FRONTEND="$frontend" node node_modules/vitest/vitest.mjs run --config vitest.config.mts
