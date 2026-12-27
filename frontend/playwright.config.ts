import { defineConfig, devices } from "@playwright/test";
import os from "node:os";
import path from "node:path";

const externalBaseUrl = process.env.PLAYWRIGHT_BASE_URL?.trim() || "";
const apiPort = process.env.TWIGGY_E2E_API_PORT || "8010";
const webPort = process.env.TWIGGY_E2E_WEB_PORT || "3010";
const isolatedDbPath =
  process.env.TWIGGY_E2E_DB_PATH ||
  path.join(os.tmpdir(), `twiggy-playwright-isolated-${Date.now()}.db`);

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  workers: 1,
  reporter: [["list"]],
  use: {
    baseURL: externalBaseUrl || `http://127.0.0.1:${webPort}`,
    trace: "on-first-retry",
  },
  projects: [
    {
      name: "laptop-chromium",
      use: {
        ...devices["Desktop Chrome"],
        viewport: { width: 1440, height: 900 },
      },
    },
    {
      name: "mobile-pwa",
      use: {
        ...devices["Pixel 7"],
        viewport: { width: 390, height: 844 },
        isMobile: true,
        hasTouch: true,
      },
    },
  ],
  ...(externalBaseUrl
    ? {}
    : {
        webServer: [
          {
            command: `python -m uvicorn app.main:app --host 127.0.0.1 --port ${apiPort}`,
            cwd: "../backend",
            url: `http://127.0.0.1:${apiPort}/health`,
            reuseExistingServer: false,
            timeout: 30000,
            env: {
              ...process.env,
              TWIGGY_DB_PATH: isolatedDbPath,
              DATABASE_URL: "",
              TWIGGY_SECRET_KEY:
                process.env.TWIGGY_SECRET_KEY || "twiggy-e2e-isolated-secret-key-2026",
              TWIGGY_ADMIN_USER_IDS:
                process.env.TWIGGY_ADMIN_USER_IDS ||
                "88888888-8888-4888-8888-888888888888",
              TWIGGY_ENABLE_SCHEDULER: "false",
            },
          },
          {
            command: `npm run start -- -H 127.0.0.1 -p ${webPort}`,
            cwd: ".",
            url: `http://127.0.0.1:${webPort}`,
            reuseExistingServer: false,
            timeout: 60000,
            env: {
              ...process.env,
              BACKEND_ORIGIN: `http://127.0.0.1:${apiPort}`,
            },
          },
        ],
      }),
});
