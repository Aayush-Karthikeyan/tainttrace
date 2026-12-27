import { homedir } from 'node:os';
import { expect, test } from 'vitest';
import { run, sanitize } from '../compose/command';

const token = 'Ab3_-'.repeat(8) + 'xyz';

test('a failed command shows both outputs without secrets', async () => {
  const script = `console.log('STOPPED: the port is in use'); console.log('token=${token}');
    console.error('Network removed'); console.error(require('node:os').homedir()); process.exit(3)`;
  const error = await run(process.execPath, ['-e', script, 'restart']).then(() => undefined, (reason: Error) => reason);
  expect(error?.message).toContain('failed (3).');
  expect(error?.message).toContain('--- stdout\nSTOPPED: the port is in use\ntoken=<secret>\n--- stderr\nNetwork removed\n<home>');
  expect(error?.message).not.toContain(token);
  expect(error?.message).not.toContain(homedir());
});

test('a successful command returns its output unchanged', async () => {
  expect(await run(process.execPath, ['-e', "console.log('0 problems, 3 s.')"])).toBe('0 problems, 3 s.\n');
});

test('digests and the end of a long output stay readable', () => {
  const digest = 'sha256:' + 'a1'.repeat(32);
  const long = Array.from({ length: 100 }, (_, index) => `line ${index}`).join('\n');
  expect(sanitize(digest)).toBe(digest);
  expect(sanitize(long).split('\n')).toHaveLength(60);
  expect(sanitize(long)).toContain('line 99');
});
