/// <reference types="vitest/config" />
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The backend (FastAPI) serves everything under /api/v1. The dev and preview servers proxy
// /api to it, so the browser only ever talks to one origin and the backend needs no CORS.
// Override the target with ABR_BACKEND_URL (default: a locally running `uvicorn` on :8000).
const backend = process.env.ABR_BACKEND_URL ?? "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: { "/api": { target: backend, changeOrigin: false } },
  },
  preview: {
    port: 4173,
    proxy: { "/api": { target: backend, changeOrigin: false } },
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/test/setup.ts"],
    css: false,
  },
});
