import { defineConfig, devices } from "@playwright/test";

/**
 * The check of a deployed application with real models (e2e-live/, README "Check of the deployed
 * application"). Run by hand only: `LIVE_BASE_URL=https://... npm run e2e:live`. It registers an
 * account, processes a book and asks questions, so it calls the models and costs money. Never
 * part of `npm run e2e` or CI, where no real model may be called.
 */
const baseURL = process.env.LIVE_BASE_URL;
if (!baseURL) {
  // No default on purpose: this must never run against an address nobody chose.
  throw new Error("Set LIVE_BASE_URL to the address of the application to check.");
}

export default defineConfig({
  testDir: "e2e-live",
  fullyParallel: false,
  workers: 1,
  retries: 0, // a second run would process the book and pay for it again
  // Processing a book and two summaries with real models; the steps have their own limits.
  timeout: 90 * 60_000,
  expect: { timeout: 20_000 },
  reporter: "list",
  outputDir: "test-results/live",
  use: {
    baseURL,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
});
