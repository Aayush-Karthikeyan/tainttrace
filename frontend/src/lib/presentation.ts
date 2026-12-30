export const activeJob = (state: string) => ['queued', 'running', 'waiting'].includes(state);
export const activeCase = (state: string) => activeJob(state) || state === 'in_progress';

const labels: Record<string, string> = {
  queued: 'Queued', running: 'Running', waiting: 'Waiting', done: 'Completed', failed: 'Failed',
  awaiting_review: 'Awaiting review', in_progress: 'In progress', closed: 'Closed', blocked: 'Blocked',
  retain: 'Retain', dismiss: 'Dismiss', defer: 'Defer', retained: 'Retained', dismissed: 'Dismissed',
  deferred: 'Deferred', source_unverified: 'Rejected: source unavailable',
  checking: 'Checking Ollama', ready: 'Model ready',
  matches_source: 'Matches source',
  matches_after_redaction: 'Matches after redaction',
  does_not_match: 'Does not match',
};

export const label = (value: string) => labels[value] ?? value.replaceAll('_', ' ');

// Why a job waits or has failed, and why the model is not ready. A job that is queued again keeps the
// reason of its last attempt. tests/test_frontend_contract.py compares these codes with the program.
const reasons: Record<string, string> = {
  insufficient_memory: 'The model is waiting for enough available system memory.',
  model_server_unavailable: 'Ollama is unavailable. Start its local server to enable model inference.',
  memory_unknown: 'Available memory could not be measured, so the model was not started.',
  real_model_disabled: 'The real model is switched off in containers. Use the native Windows application.',
  scripted_model_unavailable: 'The scripted demonstration service is unavailable.',
  model_missing: 'The configured GPT-OSS model is missing from Ollama.',
  model_changed: 'The installed model identity differs from the configured GPT-OSS model.',
  model_check_failed: 'The model readiness check failed.',
  another_investigation_running: 'Another investigation is using the model. The worker tries again shortly.',
  database_unavailable: 'The private database connection was interrupted.',
  source_unreadable: 'The project source could not be read.',
  source_changed: 'The project source changed. Run a new scan to review the current contents.',
  scan_failed: 'Semgrep could not complete the scan.',
  finding_missing: 'The finding of this job was not found.',
  project_not_configured: 'The worker has no project with this name. Check its projects file.',
  case_blocked: 'The saved case and its database records do not match, so the job was stopped.',
  conflict: 'Another process changed the saved case, or its state does not allow this step.',
  lease_expired: 'The worker stopped or lost contact before the job was finished.',
  attempts_exhausted: 'Every allowed attempt was used. Request the work again to try once more.',
  internal_error: 'An unexpected error interrupted the job. The output of the worker names the place.',
};

// A newer program can send a code that this page does not know. It is shown, and not guessed at.
export const reason = (code: string) => reasons[code]
  ?? 'No description is available for the reason “' + visibleText(code) + '”. The output of the worker or the API can say more.';

// Preserve indentation, and display control, formatting, and unusual space characters explicitly.
export function visibleText(text: string) {
  return text.replace(/[\p{Cc}\p{Cf}\p{Default_Ignorable_Code_Point}\p{Z}]/gu, (character) => {
    if (character === ' ' || character === '\n' || character === '\t') return character;
    return '⟦U+' + character.codePointAt(0)!.toString(16).toUpperCase().padStart(4, '0') + '⟧';
  });
}

export const lineRange = (start: number, end: number) => start === end ? String(start) : start + '–' + end;
export const shortId = (value: string) => value.slice(0, 8);
export const time = (value: string) => new Date(value).toLocaleString();
