import { defineConfig } from "vitest/config";
import react from "@vitejs/plugin-react";

// The development server talks to the FastAPI backend on port 8000.
// Set NOVELLIRE_API_TARGET if the backend runs elsewhere.
const apiTarget = process.env.NOVELLIRE_API_TARGET ?? "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
    proxy: {
      "/api": {
        target: apiTarget,
        changeOrigin: false,
      },
    },
  },
  build: {
    outDir: "dist",
    sourcemap: false,
    target: "es2022",
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/test/setup.ts"],
    css: false,
    restoreMocks: true,
  },
});
