import type { PlaywrightTestConfig } from '@playwright/test';
import base from './playwright.config';

// Needs a new test project: `python scripts/check_compose.py remove start`. The other parts of that script investigate
// the same alerts, and this test starts the first investigation itself.
const config: PlaywrightTestConfig = {
  ...base,
  testDir: './tests/compose',
  // A button that never appears then fails after 30 seconds and is named, and does not use up the whole test time.
  use: { ...base.use, baseURL: 'http://127.0.0.1:3000', actionTimeout: 30000 },
  webServer: undefined,
};
export default config;
