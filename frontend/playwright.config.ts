import { defineConfig } from "@playwright/test";
import { tmpdir } from "node:os";
import { join } from "node:path";

// End-to-end run of the jury script against a real backend on a throw-away SQLite DB.
const PORT = 8777;
const dbFile = join(tmpdir(), `kdr-oee-e2e-${process.pid}.db`).replace(/\\/g, "/");
const python = process.env.OEE_TEST_PYTHON ?? (process.platform === "win32" ? "../backend/.venv/Scripts/python.exe" : "../backend/.venv/bin/python");

export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  expect: { timeout: 10_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [["list"], ["html", { open: "never", outputFolder: "e2e-report" }]],
  outputDir: "e2e-results",
  use: {
    baseURL: `http://127.0.0.1:${PORT}`,
    channel: process.env.OEE_TEST_BROWSER ? undefined : "chrome",
    launchOptions: { executablePath: process.env.OEE_TEST_BROWSER },
    viewport: { width: 1500, height: 1000 },
    locale: "ru-RU",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  webServer: [
    {
      command: `npm run build && "${python}" -m uvicorn --factory app.main:create_app --app-dir ../backend --host 127.0.0.1 --port ${PORT}`,
      url: `http://127.0.0.1:${PORT}/api/health`,
      env: { OEE_DATABASE_URL: `sqlite:///${dbFile}`, OEE_LLM_API_KEY: "", OEE_AUTO_IMPORT: "true", OEE_DEMO_MODE: "true" },
      reuseExistingServer: false,
      timeout: 60_000,
    },
  ],
});
