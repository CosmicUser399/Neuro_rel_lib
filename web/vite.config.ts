import path from "node:path";
import { fileURLToPath } from "node:url";

import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

const root = path.dirname(fileURLToPath(import.meta.url));

export default defineConfig({
  plugins: [react()],
  resolve: {
    alias: {
      "@contracts": path.resolve(root, "../schemas/chat-api.ts"),
    },
  },
  server: {
    proxy: {
      "/api": process.env.E2E_API ?? "http://127.0.0.1:8000",
    },
  },
  test: {
    environment: "jsdom",
    setupFiles: "./src/test/setup.ts",
    exclude: [
      "e2e/**",
      "**/node_modules/**",
      "**/dist/**",
    ],
  },
});
