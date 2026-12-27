import { execFile } from 'node:child_process';
import { readFile } from 'node:fs/promises';
import { promisify } from 'node:util';
import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Page } from '@playwright/test';

const home = '../.local/compose-check/';

async function signIn(page: Page) {
  await expect(page.getByRole('heading', { name: 'Open your local workspace' })).toBeVisible();
  await page.getByLabel('Startup token').fill((await readFile(home + 'startup-token.txt', 'utf8')).trim());
  await page.getByRole('button', { name: 'Sign in' }).click();
}

async function checkPage(page: Page) {
  await expect(page.getByRole('note')).toContainText('Scripted demonstration. No AI model runs here.');
  await expect(page.getByText(/AI recommendation/)).toHaveCount(0);
  const result = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']).analyze();
  expect(result.violations.map((item) => item.id)).toEqual([]);
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
}

test('scripted demonstration in containers, with a full stop and start', async ({ page }, testInfo) => {
  const errors: string[] = [];
  page.on('pageerror', (error) => errors.push(error.message));
  page.on('console', (message) => { if (/content security policy/i.test(message.text())) errors.push(message.text()); });

  await page.goto('/');
  await expect(page.getByText('.local/compose/startup-token.txt')).toBeVisible();
  await checkPage(page);
  await signIn(page);
  // A slow page change must not let the scan use the previous project.
  await page.route('**/?project=crossfile*', async (route) => {
    await new Promise((resolve) => setTimeout(resolve, 1500));
    await route.continue();
  }, { times: 1 });
  await page.getByLabel('Authorized project').selectOption('crossfile');
  await expect(page.getByRole('button', { name: 'Scan project' })).toBeDisabled({ timeout: 1000 });
  await page.getByRole('button', { name: 'Scan project' }).click();
  await expect(page.getByRole('table')).toContainText('Orders.java', { timeout: 60000 });
  await checkPage(page);

  await page.getByRole('row').filter({ hasText: 'Lines 12' }).getByRole('button', { name: /Start investigation/ }).click();
  await expect(page).toHaveURL(/\/investigations\//);
  const address = page.url();
  await expect(page.getByRole('heading', { name: 'Scripted demonstration answer' })).toBeVisible();
  await expect(page.getByText('No AI model produced this answer.', { exact: false })).toBeVisible();
  await expect(page.getByText('scripted-demonstration')).toBeVisible();
  await expect(page.getByText('R · Rule-cited line')).toBeVisible();
  await expect(page.getByText('Matches source', { exact: true })).toBeVisible();
  await expect(page.getByRole('option', { name: /Helper method/ }).first()).toBeAttached();
  await expect(page.getByText('Awaiting review', { exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByRole('heading', { name: 'Scripted demonstration answer' })).toBeVisible();

  await page.getByRole('radio', { name: 'Retain' }).check();
  await page.getByLabel('Rationale').fill('The demonstration keeps this alert.');
  await page.getByLabel('Reviewer label').fill('Demonstration reviewer');
  await page.getByRole('button', { name: 'Record decision' }).click();
  await expect(page.getByText('Final human decision: Retained.')).toBeVisible();
  await checkPage(page);
  await page.screenshot({ path: testInfo.outputPath('scripted-investigation.png'), fullPage: true });

  const python = process.platform === 'win32' ? '../.venv/Scripts/python.exe' : 'python3';
  const { stdout } = await promisify(execFile)(python, ['../scripts/check_compose.py', 'restart']);
  expect(stdout).toContain('0 problems');
  await page.reload();
  await signIn(page);
  await expect(page).toHaveURL(address);
  await expect(page.getByText('Final human decision: Retained.')).toBeVisible();
  await expect(page.getByText('Reviewer label: Demonstration reviewer')).toBeVisible();

  await page.getByRole('link', { name: 'System status' }).click();
  await expect(page.getByRole('heading', { name: 'Scripted demonstration' })).toBeVisible();
  await expect(page.getByText('Demonstration ready')).toBeVisible();
  await expect(page.getByText('Not measured in containers')).toBeVisible();
  await expect(page.getByText('Connected to PostgreSQL')).toBeVisible();
  await checkPage(page);
  await page.setViewportSize({ width: 390, height: 840 });
  await checkPage(page);
  await page.screenshot({ path: testInfo.outputPath('scripted-status-narrow.png'), fullPage: true });
  expect(errors).toEqual([]);
});
