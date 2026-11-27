import path from "node:path";
import react from "@vitejs/plugin-react";
import { defineConfig, searchForWorkspaceRoot } from "vite";
import { serveDownload } from "./downloads";

const fixtures = path.resolve(__dirname, "../../test-fixtures/phase-mocks");

export default defineConfig({
  root: __dirname,
  publicDir: fixtures,
  plugins: [
    react(),
    {
      name: "phase-fixture-files",
      configureServer(server) {
        server.middlewares.use(serveDownload);
      },
      configurePreviewServer(server) {
        server.middlewares.use(serveDownload);
      },
    },
  ],
  define: { "process.env.NEXT_PUBLIC_MAX_UPLOAD_SIZE_MB": JSON.stringify("50") },
  resolve: { alias: { "@": path.resolve(__dirname, "../src") } },
  server: {
    host: "127.0.0.1",
    port: 4175,
    strictPort: true,
    fs: { allow: [searchForWorkspaceRoot(__dirname), fixtures] },
  },
});
