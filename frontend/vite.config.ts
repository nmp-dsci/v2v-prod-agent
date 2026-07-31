import path from "node:path";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { defineConfig } from "vite";

// The FastAPI admin API (src/v2v_agent/api/main.py) serves everything under
// /api, so the dev server proxies that prefix straight through and the client
// only ever talks in relative paths — no base-URL config, no CORS.
// V2V_API_PORT lets you point at a non-default backend when :8000 is taken.
const apiPort = process.env.V2V_API_PORT ?? "8000";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
    },
  },
  server: {
    host: true,
    port: 5240,
    strictPort: true,
    proxy: {
      "/api": {
        target: `http://localhost:${apiPort}`,
        changeOrigin: true,
      },
    },
  },
});
