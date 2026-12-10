import path from "node:path";
import { fileURLToPath } from "node:url";

import { defineConfig } from "@playwright/test";

const web = path.dirname(fileURLToPath(import.meta.url));
const repo = path.resolve(web, "..");
const channel = process.env.PLAYWRIGHT_CHANNEL;

export default defineConfig({
    testDir: "./e2e",
    timeout: 90_000,
    outputDir: path.join(repo, "data", "playwright"),
    reporter: "list",
    use: {
        baseURL: "http://127.0.0.1:5174",
        trace: "off",
        ...(channel === "msedge" || channel === "chrome"
            ? { channel }
            : {}),
    },
    webServer: [
        {
            command:
                "uv run neuro-rel serve --root data/e2e-corpus " +
                "--database data/e2e-chat.sqlite --port 8001",
            cwd: repo,
            url: "http://127.0.0.1:8001/api/health",
            timeout: 240_000,
            reuseExistingServer: false,
        },
        {
            command: "npm run dev -- --host 127.0.0.1 --port 5174",
            cwd: web,
            url: "http://127.0.0.1:5174",
            timeout: 60_000,
            env: {
                VITE_USE_MOCKS: "false",
                E2E_API: "http://127.0.0.1:8001",
            },
        },
    ],
});
