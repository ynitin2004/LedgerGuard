import { defineConfig, devices } from "@playwright/test";

/**
 * End-to-end tests against the real stack (ADR-045): the API on 127.0.0.1:8000, the
 * workers, and the hosted Supabase Auth project. Logins come from e2e/.users.json, written
 * by backend/scripts/seed_dashboard_users.py. Local only: CI has no Supabase secret.
 */
const PORT = 3001;
const BASE_URL = `http://127.0.0.1:${PORT}`;

export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  expect: { timeout: 10_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [["list"], ["html", { open: "never" }]],
  use: {
    baseURL: BASE_URL,
    trace: "retain-on-failure",
    video: "on", // the M9 acceptance asks for a recorded end-to-end flow
    screenshot: "only-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } } }],
  webServer: {
    command: `npm run build && npm run start -- -H 127.0.0.1 -p ${PORT}`,
    url: `${BASE_URL}/login`,
    reuseExistingServer: true,
    timeout: 240_000,
  },
});
