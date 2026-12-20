import { defineConfig, devices } from "@playwright/test";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";

// End-to-end tests run the real frontend against the real backend in offline mode
// (scripted model, fake Google Workspace MCP server, deterministic embeddings).
const API_PORT = 8799;
const WEB_PORT = 5199;
const backendDir = resolve(import.meta.dirname, "../backend");
const python = process.env.ATRIUM_PYTHON ?? join(backendDir, ".venv/bin/python");

export const SEED_DOCS = join(backendDir, "testkit/seed/docs");

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["github"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: `http://127.0.0.1:${WEB_PORT}`,
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      command: `${python} -m testkit.demo_server --port ${API_PORT} --fresh --data-dir ${join(tmpdir(), "atrium-e2e")}`,
      cwd: backendDir,
      url: `http://127.0.0.1:${API_PORT}/api/health`,
      timeout: 120_000,
      reuseExistingServer: false,
    },
    {
      command: `npx vite --host 127.0.0.1 --port ${WEB_PORT} --strictPort`,
      env: { ATRIUM_API_URL: `http://127.0.0.1:${API_PORT}` },
      url: `http://127.0.0.1:${WEB_PORT}`,
      timeout: 60_000,
      reuseExistingServer: false,
    },
  ],
});
