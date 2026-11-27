import { defineConfig, devices } from "@playwright/test";
import { fileURLToPath } from "node:url";

const host = process.env.STUFFMAP_SYNC_TEST_HOST ?? "127.0.0.1";
const port = Number(process.env.STUFFMAP_SYNC_TEST_PORT ?? 18090);
const python = process.env.STUFFMAP_SYNC_TEST_PYTHON ?? "python3";
const baseURL = `http://${host}:${port}`;

export default defineConfig({
  testDir: "./tests",
  timeout: 45_000,
  workers: 1,
  use: { baseURL, locale: "en-US", actionTimeout: 8_000, trace: "retain-on-failure" },
  webServer: {
    cwd: fileURLToPath(new URL("../", import.meta.url)),
    command: `${JSON.stringify(python)} tests/run_test_server.py --host ${JSON.stringify(host)} --port ${port}`,
    url: `${baseURL}/api/v1/health`,
  },
  projects: [
    { name: "chromium", use: devices["Desktop Chrome"] },
    { name: "firefox", use: devices["Desktop Firefox"] },
    { name: "webkit", use: devices["Desktop Safari"] },
  ],
});
