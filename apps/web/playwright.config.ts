import { defineConfig, devices } from "@playwright/test";

const externalBaseUrl = process.env.E2E_BASE_URL;

export default defineConfig({
  testDir: "./tests/e2e",
  timeout: 90_000,
  fullyParallel: false,
  retries: process.env.CI ? 1 : 0,
  use: {
    baseURL: externalBaseUrl ?? "http://127.0.0.1:3011",
    trace: "on-first-retry",
  },
  webServer: externalBaseUrl
    ? undefined
    : [
        {
          command:
            "rm -f /tmp/feynman_e2e.db && DATABASE_URL=sqlite+aiosqlite:////tmp/feynman_e2e.db GEMINI_API_KEY='' .venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8011",
          cwd: "../api",
          url: "http://127.0.0.1:8011/health",
          reuseExistingServer: false,
          timeout: 30_000,
        },
        {
          command:
            "NEXT_PUBLIC_API_URL=http://127.0.0.1:8011 NEXT_PUBLIC_WS_URL=ws://127.0.0.1:8011 NEXT_DIST_DIR=.next-e2e npx next dev -p 3011 -H 127.0.0.1",
          cwd: ".",
          url: "http://127.0.0.1:3011",
          reuseExistingServer: false,
          timeout: 120_000,
        },
      ],
  projects: [
    {
      name: "chromium",
      use: { ...devices["Desktop Chrome"] },
    },
  ],
});
