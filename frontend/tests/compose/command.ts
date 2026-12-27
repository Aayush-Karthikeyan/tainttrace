import { execFile } from 'node:child_process';
import { homedir } from 'node:os';

const shownLines = 60;
// Every password, startup token and session of TaintTrace has 43 of these characters. Image digests are longer.
const secret = /(?<![\w-])[\w-]{43}(?![\w-])/g;

export function sanitize(text: string) {
  return text.replaceAll(homedir(), '<home>').replace(secret, '<secret>').trimEnd().split(/\r?\n/).slice(-shownLines).join('\n');
}

/** Run a program and return its output. A failure shows both outputs, because the reason is often only in the first. */
export function run(program: string, words: string[]): Promise<string> {
  return new Promise((resolve, reject) => {
    execFile(program, words, { maxBuffer: 4 * 1024 * 1024 }, (error, stdout, stderr) => {
      if (!error) return resolve(stdout);
      const reason = error.code ?? error.signal ?? 'unknown';
      reject(new Error(`${sanitize(words.join(' '))} failed (${reason}).\n--- stdout\n${sanitize(stdout)}\n--- stderr\n${sanitize(stderr)}`));
    });
  });
}
