import type { PlaywrightTestConfig } from '@playwright/test';
import base from './playwright.config';

// The test project of scripts/check_compose.py must already run on the published port.
const config: PlaywrightTestConfig = {
  ...base,
  testDir: './tests/compose',
  use: { ...base.use, baseURL: 'http://127.0.0.1:3000' },
  webServer: undefined,
};
export default config;
