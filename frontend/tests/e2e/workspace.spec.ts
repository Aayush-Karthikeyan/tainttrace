import { spawn, type ChildProcessWithoutNullStreams } from 'node:child_process';
import { readFile } from 'node:fs/promises';
import { createInterface } from 'node:readline';
import { resolve } from 'node:path';
import type { Schema } from '../../src/lib/api';
import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Page } from '@playwright/test';

type Signal = { event: string; token_file?: string };
let services: ChildProcessWithoutNullStreams;
let tokenFile: string;
const signals = new Map<string, Signal>();
let serviceFailure = '';

async function awaitSignal(event: string) {
  await expect.poll(() => signals.has(event) || services.exitCode !== null, {
    timeout: 55000, message: 'Waiting for test services: ' + event,
  }).toBe(true);
  const signal = signals.get(event);
  if (!signal) throw new Error('Isolated services exited before ' + event + ': ' + serviceFailure);
  signals.delete(event);
  return signal;
}

async function control(command: string) {
  services.stdin.write(command + '\n');
  await awaitSignal(command);
}

async function signIn(page: Page) {
  const token = (await readFile(tokenFile, 'utf8')).trim();
  await page.getByLabel('Startup token').fill(token);
  await page.getByRole('button', { name: 'Sign in' }).click();
}

async function checkAccessibility(page: Page) {
  const result = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa']).analyze();
  expect(result.violations.map((item) => ({ id: item.id, nodes: item.nodes.map((node) => node.target) }))).toEqual([]);
}

test.beforeAll(async () => {
  services = spawn(resolve('../.venv/Scripts/python.exe'), ['-B', 'tests/e2e/services.py'], {
    env: { ...process.env, TAINTTRACE_BROWSER_TEST: 'isolated', PYTHONUNBUFFERED: '1' },
    windowsHide: true,
  });
  services.stderr.setEncoding('utf8').on('data', (chunk: string) => { serviceFailure = (serviceFailure + chunk).slice(-3000); });
  createInterface({ input: services.stdout }).on('line', (line) => {
    const signal = JSON.parse(line) as Signal;
    signals.set(signal.event, signal);
  });
  tokenFile = (await awaitSignal('ready')).token_file!;
});

test.afterAll(async () => {
  if (!services || services.exitCode !== null) return;
  const exited = new Promise<number | null>((done) => services.once('exit', done));
  services.stdin.end('shutdown\n');
  expect(await exited, serviceFailure).toBe(0);
});

test('production workflow through the real loopback proxy and isolated PostgreSQL', async ({ page, request }, testInfo) => {
  const pageErrors: string[] = [];
  page.on('pageerror', (error) => pageErrors.push(error.message));
  const first = await page.goto('/');
  expect(first?.headers()['content-security-policy']).toMatch(/script-src 'self' 'nonce-[^']+' 'strict-dynamic'/);
  expect(first?.headers()['content-security-policy']).not.toContain('unsafe-eval');
  expect(first?.headers()['cache-control']).toContain('no-store');
  expect(first?.headers()['x-content-type-options']).toBe('nosniff');
  await expect(page.getByRole('heading', { name: 'Open your local workspace' })).toBeVisible();
  await page.keyboard.press('Tab');
  await expect(page.getByRole('link', { name: 'Skip to main content' })).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('main')).toBeFocused();
  await checkAccessibility(page);

  const token = (await readFile(tokenFile, 'utf8')).trim();
  const loginPath = '/api/v1/session';
  expect((await request.post(loginPath, { data: { token } })).status()).toBe(403);
  expect((await request.post(loginPath, {
    data: { token }, headers: { Origin: 'https://example.invalid', 'X-TaintTrace-Request': '1' },
  })).status()).toBe(403);
  const forwarded = await request.post(loginPath, {
    data: { token }, headers: { Origin: 'http://127.0.0.1:13000', 'X-TaintTrace-Request': '1', 'X-Forwarded-Host': 'example.invalid' },
  });
  expect(forwarded.status()).toBe(200);
  expect(forwarded.headers()['set-cookie']).toMatch(/HttpOnly.*SameSite=strict/i);
  expect(forwarded.headers()['cache-control']).toContain('no-store');
  expect(forwarded.headers()['content-security-policy']).toContain("default-src 'none'");
  expect((await request.get('/api/v1/openapi')).status()).toBe(404);
  await page.getByLabel('Startup token').fill('invalid-startup-token');
  await page.getByRole('button', { name: 'Sign in' }).click();
  await expect(page.getByRole('main').getByRole('alert')).toContainText('startup token is not valid');
  await signIn(page);
  await expect(page.getByRole('heading', { name: 'Findings queue' })).toBeVisible();
  await expect(page.getByLabel('Startup token')).toHaveCount(0);
  const cookies = await page.context().cookies();
  expect(cookies.find((cookie) => cookie.name === 'tainttrace_session')).toMatchObject({
    httpOnly: true, sameSite: 'Strict', domain: '127.0.0.1',
  });
  expect(await page.evaluate(() => [localStorage.length, sessionStorage.length, document.cookie])).toEqual([0, 0, '']);
  await page.getByLabel('Authorized project').selectOption('demo');
  await page.getByRole('button', { name: 'Scan project' }).click();
  await expect(page.getByRole('status', { name: 'Tracked job' })).toContainText('Queued');
  await page.getByRole('button', { name: 'Scan project' }).click();
  await expect(page.getByText('This work already exists.')).toBeVisible();
  await control('start-worker');
  await expect(page.getByRole('status', { name: 'Tracked job' })).toContainText('Completed', { timeout: 60000 });
  await expect(page.getByRole('table')).toContainText('ConcatenatedQuery.java');
  await page.getByRole('navigation', { name: 'Findings pagination' }).getByRole('button', { name: 'Next' }).click();
  await expect(page.getByRole('table')).toContainText('Sample17.java');
  await page.getByRole('navigation', { name: 'Findings pagination' }).getByRole('button', { name: 'Previous' }).click();
  await expect(page.getByRole('table')).toContainText('ConcatenatedQuery.java');
  await page.getByLabel('Search this page').fill('Concatenated');
  await expect(page.getByRole('table').getByRole('button', { name: /Start investigation/ })).toHaveCount(1);
  await page.getByLabel('Search this page').clear();
  await checkAccessibility(page);
  await page.getByLabel('Search this page').blur();
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.mouse.move(0, 0);
  await page.screenshot({ path: testInfo.outputPath('findings.png') });

  const queued = page.waitForResponse((response) =>
    response.request().method() === 'POST' && response.url().endsWith('/investigations'));
  await page.getByRole('button', { name: 'Start investigation for ConcatenatedQuery.java' }).click();
  const result = await (await queued).json();
  await expect(page).toHaveURL(/\/investigations\//);
  const investigationUrl = page.url();
  const repeat = await page.request.post(new URL((await queued).url()).pathname, {
    headers: { 'X-TaintTrace-Request': '1' },
  });
  expect(repeat.status()).toBe(200);
  expect(await repeat.json()).toMatchObject({ created: false, job: { id: result.job.id } });
  await expect(page.getByText('The model is waiting for enough available system memory.')).toBeVisible();
  await control('stop-worker');
  await control('model-ready');
  await control('start-worker');
  await expect(page.getByRole('status').filter({ hasText: /Investigation status/ }))
    .toContainText(/Investigation status (Running|In progress)/);
  await expect(page.getByText('AI recommendation — likely vulnerable')).toBeVisible({ timeout: 55000 });
  await expect(page.getByText('Matches source', { exact: true })).toBeVisible();
  await expect(page.getByText('Matches after redaction', { exact: true })).toBeVisible();
  await expect(page.getByText('Does not match', { exact: true })).toBeVisible();
  await expect(page.getByRole('region', { name: 'Source code with original line numbers' })).toContainText('⟦U+202E⟧');
  await expect(page.locator('model-fixture, source-fixture')).toHaveCount(0);
  await page.getByRole('button', { name: 'Go to source line 6' }).click();
  await expect(page.locator('.code-line:focus')).toContainText('BenchmarkTest31415');

  await page.getByRole('radio', { name: 'Dismiss' }).check();
  await page.getByLabel('Rationale').fill('Demonstrating the dismissal confirmation.');
  await page.getByRole('button', { name: 'Record decision' }).click();
  await expect(page.getByRole('dialog')).toBeVisible();
  await checkAccessibility(page);
  await expect(page.getByRole('button', { name: 'Cancel' })).toBeFocused();
  await page.keyboard.press('Escape');
  await expect(page.getByRole('dialog')).toHaveCount(0);
  await expect(page.getByRole('button', { name: 'Record decision' })).toBeFocused();
  await page.getByRole('radio', { name: 'Defer' }).check();
  await page.getByLabel('Rationale').fill('Preserve the scanner alert while reviewing fixture context.');
  await page.getByLabel('Reviewer label').fill('Fixture reviewer');
  let firstDecision: Schema['ReviewIn'] | undefined;
  await page.route('**/reviews', async (route) => {
    firstDecision = route.request().postDataJSON();
    await route.abort('failed');
  }, { times: 1 });
  await page.getByRole('button', { name: 'Record decision' }).click();
  await expect(page.getByText(/earlier submission has an uncertain outcome/)).toBeVisible();
  await page.reload();
  await expect(page.getByText(/To retry, enter the same action/)).toBeVisible();
  const stored = await page.evaluate(() => Object.values(sessionStorage));
  expect(stored).toHaveLength(1);
  expect(stored[0]).not.toContain('Preserve the scanner alert');
  expect(stored[0]).not.toContain('Fixture reviewer');
  await page.getByRole('radio', { name: 'Defer' }).check();
  await page.getByLabel('Rationale').fill('Different decision.');
  await page.getByLabel('Reviewer label').fill('Fixture reviewer');
  await page.getByRole('button', { name: 'Retry same decision' }).click();
  await expect(page.getByText(/differs from the earlier submission/)).toBeVisible();
  await page.getByLabel('Rationale').fill('Preserve the scanner alert while reviewing fixture context.');
  const retried = page.waitForRequest((candidate) => candidate.url().endsWith('/reviews'));
  await page.getByRole('button', { name: 'Retry same decision' }).click();
  expect((await retried).postDataJSON()).toEqual(firstDecision);
  await expect(page.getByText('Deferral recorded.')).toBeVisible();
  const duplicate = await page.request.post('/api/v1/investigations/' + result.job.investigation_id + '/reviews', {
    data: firstDecision,
    headers: { 'X-TaintTrace-Request': '1' },
  });
  expect(duplicate.status()).toBe(200);
  expect((await duplicate.json()).history).toHaveLength(1);
  await expect(page.getByText('Reviewer label: Fixture reviewer')).toBeVisible();
  await checkAccessibility(page);
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.mouse.move(0, 0);
  await page.screenshot({ path: testInfo.outputPath('investigation.png'), fullPage: true });
  await page.getByRole('region', { name: 'Source evidence viewer' }).screenshot({ path: testInfo.outputPath('evidence.png') });
  await page.getByRole('region', { name: 'Review history' }).screenshot({ path: testInfo.outputPath('history.png') });
  await page.setViewportSize({ width: 320, height: 800 });
  await checkAccessibility(page);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(320);
  await page.setViewportSize({ width: 1440, height: 960 });

  const stale = await page.request.post('/api/v1/investigations/' + result.job.investigation_id + '/reviews', {
    data: { request_id: 'stale-browser-request', revision: 0, action: 'retain', rationale: 'Old revision.' },
    headers: { 'X-TaintTrace-Request': '1' },
  });
  expect(stale.status()).toBe(409);
  await control('stop-api');
  await page.getByRole('button', { name: 'Refresh investigation' }).click();
  await expect(page.getByRole('main').getByRole('alert')).toContainText('local API is unavailable');
  await expect(page.getByRole('button', { name: 'Record decision' })).toBeDisabled();
  await control('start-api');
  await expect(page.getByRole('heading', { name: 'Open your local workspace' })).toBeVisible();
  await expect(page.getByLabel('Startup token')).toBeFocused();
  await signIn(page);
  await expect(page).toHaveURL(investigationUrl);
  await expect(page.getByText('Reviewer label: Fixture reviewer')).toBeVisible();

  await control('change-source');
  await page.getByRole('button', { name: 'Refresh investigation' }).click();
  await expect(page.getByText('The project source has changed or cannot be verified.')).toBeVisible();
  await expect(page.getByText('Matches after redaction', { exact: true })).toHaveCount(0);
  await expect(page.getByText('Reviewer label: Fixture reviewer')).toBeVisible();
  await expect(page.getByRole('button', { name: 'Record decision' })).toBeDisabled();

  await control('restore-source');
  await page.getByRole('button', { name: 'Refresh investigation' }).click();
  await page.getByRole('radio', { name: 'Retain' }).check();
  await page.getByLabel('Rationale').fill('The restored fixture source supports retaining the alert.');
  await page.getByLabel('Reviewer label').fill('Final fixture reviewer');
  await page.getByRole('button', { name: 'Record decision' }).click();
  await expect(page.getByText('Final human decision: Retained.')).toBeVisible();
  await control('stop-api');
  await control('start-api');
  await page.reload();
  await expect(page.getByRole('heading', { name: 'Open your local workspace' })).toBeVisible();
  await signIn(page);
  await expect(page).toHaveURL(investigationUrl);
  await expect(page.getByText('Final human decision: Retained.')).toBeVisible();
  await expect(page.getByText('Reviewer label: Final fixture reviewer')).toBeVisible();
  await control('change-source');

  await page.getByRole('link', { name: 'Findings', exact: true }).click();
  await page.getByRole('navigation', { name: 'Findings pagination' }).getByRole('button', { name: 'Next' }).click();
  await page.getByRole('button', { name: 'Start investigation for Sample17.java' }).click();
  await expect(page.getByText('The project source changed. Run a new scan to review the current contents.')).toBeVisible();
  await expect(page.getByText('Failed', { exact: true })).toBeVisible();

  await page.getByRole('link', { name: 'Findings queue' }).click();
  const input = page.getByLabel('Semgrep JSON report');
  await input.setInputFiles({
    name: 'large.json', mimeType: 'application/json', buffer: Buffer.alloc(2 * 1024 * 1024 + 1),
  });
  await expect(page.getByRole('button', { name: 'Import report' })).toBeDisabled();
  expect((await page.request.post('/api/v1/projects/demo/imports', {
    data: Buffer.alloc(2 * 1024 * 1024 + 1), headers: { 'Content-Type': 'application/json', 'X-TaintTrace-Request': '1' },
  })).status()).toBe(413);
  const rawReport = {
    version: '1.0', errors: [], paths: { scanned: ['ConcatenatedQuery.java'] },
    results: [{
      check_id: 'fixture-import-rule', path: 'ConcatenatedQuery.java',
      start: { line: 7, col: 9, offset: 0 }, end: { line: 7, col: 82, offset: 1 },
      extra: { severity: 'WARNING', message: 'Fixture import', metadata: { cwe: ['CWE-89'] }, lines: '' },
    }],
  };
  await input.setInputFiles({ name: 'report.json', mimeType: 'application/json', buffer: Buffer.from(JSON.stringify(rawReport)) });
  await page.getByRole('button', { name: 'Import report' }).click();
  await expect(page.getByRole('status', { name: 'Tracked job' })).toContainText('Completed');
  await expect(page.getByRole('table')).toContainText('Imported report');

  await page.getByLabel('Authorized project').selectOption('crossfile');
  await expect(page).toHaveURL(/project=crossfile/);
  await page.getByRole('button', { name: 'Scan project' }).click();
  await expect(page.getByRole('table')).toContainText('Orders.java');
  await control('slow-model');
  const crossQueued = page.waitForResponse((response) =>
    response.request().method() === 'POST' && response.url().endsWith('/investigations'));
  await page.getByRole('row').filter({ hasText: 'Lines 12' })
    .getByRole('button', { name: /Start investigation/ }).click();
  const crossJob = (await (await crossQueued).json()).job as Schema['JobOut'];
  await expect.poll(async () => {
    const response = await page.request.get('/api/v1/jobs/' + crossJob.id);
    return (await response.json()).state;
  }).toBe('running');
  await control('interrupt-worker');
  await control('start-worker');
  const helper = page.getByRole('option', { name: /Helper method.*support\/Keys.java/ }).first();
  await expect(helper).toBeAttached({ timeout: 35000 });
  await page.getByLabel('Evidence record').selectOption((await helper.getAttribute('value'))!);
  await expect(page.getByRole('region', { name: 'Source code with original line numbers' })).toContainText('static String');
  await expect(page.getByText('Awaiting review', { exact: true })).toBeVisible();
  const recovered = await page.request.get('/api/v1/jobs/' + crossJob.id);
  expect(await recovered.json()).toMatchObject({ id: crossJob.id, state: 'done' });
  await page.getByRole('link', { name: 'Findings queue' }).click();
  await page.getByRole('row').filter({ hasText: 'Lines 41' })
    .getByRole('button', { name: /Start investigation/ }).click();
  await expect(page.getByRole('region', { name: 'Missing evidence' }).getByRole('list')).toBeVisible();
  await checkAccessibility(page);
  await page.getByRole('link', { name: 'Findings queue' }).click();
  await page.getByLabel('Authorized project').selectOption('demo');
  await expect(page).toHaveURL(/project=demo/);

  await control('stop-worker');
  const all = await page.request.get('/api/v1/findings?project=demo&limit=100');
  const latest = await all.json() as Schema['FindingPage'];
  const otherFindings = latest.items.filter((item) => !item.latest_investigation_id && !item.active_job);
  expect(otherFindings.length).toBeGreaterThanOrEqual(15);
  for (const finding of otherFindings.slice(0, 15)) {
    expect((await page.request.post('/api/v1/findings/' + finding.id + '/investigations',
      { headers: { 'X-TaintTrace-Request': '1' } })).status()).toBe(202);
  }
  await page.getByRole('button', { name: 'Refresh jobs' }).click();
  const jobsNav = page.getByRole('navigation', { name: 'Jobs pagination' });
  await jobsNav.getByRole('button', { name: 'Next' }).click();
  await expect(jobsNav).toContainText('Page 2');
  await jobsNav.getByRole('button', { name: 'Previous' }).click();
  await expect(jobsNav).toContainText('Page 1');

  await page.getByRole('link', { name: 'System status' }).click();
  await expect(page.getByRole('heading', { name: 'System status' })).toBeVisible();
  await expect(page.getByText('Model ready', { exact: true })).toBeVisible();
  await control('stop-database');
  await page.getByRole('button', { name: 'Refresh status' }).click();
  await expect(page.getByText(/Job counts are unavailable/)).toBeVisible();
  await checkAccessibility(page);
  await control('start-database');
  await expect(page.getByRole('region', { name: 'Job queue' }).getByText('15', { exact: true })).toBeVisible();
  await checkAccessibility(page);
  await page.screenshot({ path: testInfo.outputPath('system-status.png'), fullPage: true });
  await page.setViewportSize({ width: 390, height: 840 });
  await checkAccessibility(page);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.screenshot({ path: testInfo.outputPath('system-status-narrow.png'), fullPage: true });
  expect(pageErrors).toEqual([]);
});
