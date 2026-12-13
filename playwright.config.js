// Browser test: starts the API in demo mode on a temporary data folder, then drives /app in Chromium
// with a fake microphone. Run: npx playwright test   (PYTHON=... to pick the interpreter, default "python")
const { defineConfig } = require('@playwright/test');
const os = require('os');
const path = require('path');

const PORT = 8010;
module.exports = defineConfig({
  testDir: 'frontend/e2e',
  timeout: 60_000,
  retries: 0,
  use: {
    baseURL: `http://127.0.0.1:${PORT}`,
    browserName: 'chromium',
    viewport: { width: 390, height: 844 },
    permissions: ['microphone'],
    launchOptions: { args: ['--use-fake-ui-for-media-stream', '--use-fake-device-for-media-stream'] },
    trace: 'retain-on-failure',
  },
  webServer: {
    command: `${process.env.PYTHON || 'python'} -m uvicorn backend.app.main:app --port ${PORT}`,
    url: `http://127.0.0.1:${PORT}/api/health`,
    timeout: 60_000,
    reuseExistingServer: false,
    env: { ...process.env, SARVAM_API_KEY: '', SEED_DEMO: '1',
           DATA_DIR: path.join(os.tmpdir(), `bol-didi-e2e-${Date.now()}`) },
  },
});
