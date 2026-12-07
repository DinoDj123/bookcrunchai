import { defineConfig, devices } from "@playwright/test";

/**
 * The end-to-end test (specification 10.1). It needs the e2e stack of docker-compose.e2e.yml:
 * `npm run e2e:up`, then `npm run e2e`. E2E_BASE_URL points it at another address.
 */
export default defineConfig({
  testDir: "e2e",
  // One test on one stack: nothing to run in parallel, and no retry that would hide a flaky step.
  fullyParallel: false,
  workers: 1,
  retries: 0,
  forbidOnly: !!process.env.CI,
  // The whole path, with a real book being parsed, chunked and embedded on the way.
  timeout: 180_000,
  expect: { timeout: 15_000 },
  reporter: "list",
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:8099",
    // The recording of a failed run (npx playwright show-trace <file>); CI keeps it as an artifact.
    trace: "retain-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
});
