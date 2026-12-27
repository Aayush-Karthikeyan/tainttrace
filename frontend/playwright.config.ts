import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: './tests/e2e',
  timeout: 200000,
  expect: { timeout: 20000 },
  workers: 1,
  fullyParallel: false,
  use: {
    baseURL: 'http://127.0.0.1:13000',
    ...(process.platform === 'win32' ? { channel: 'msedge' } : {}),
    viewport: { width: 1440, height: 960 },
    reducedMotion: 'reduce',
    trace: 'off',
    screenshot: 'off',
    video: 'off',
  },
  webServer: {
    command: 'node scripts/next.mjs build && node scripts/next.mjs start --hostname 127.0.0.1 --port 13000',
    url: 'http://127.0.0.1:13000',
    reuseExistingServer: false,
    timeout: 240000, // Includes a production build. A hosted Windows runner has few processors and no build cache.
    env: { TAINTTRACE_BROWSER_TEST: 'isolated' },
  },
});
