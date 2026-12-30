import { render, screen } from '@testing-library/react';
import { expect, it } from 'vitest';
import { JobSummary } from '@/components/ui';
import type { Schema } from '@/lib/api';
import { label, reason } from '@/lib/presentation';

const job: Schema['JobOut'] = {
  id: '12345678-0000-4000-8000-000000000000', kind: 'investigation', project: 'demo', state: 'failed',
  attempts: 2, max_attempts: 2, wait_reason: null, last_error: null, finding_id: null, investigation_id: null,
  scan_id: null,
  created_at: '2026-01-01T00:00:00Z', updated_at: '2026-01-01T00:00:00Z',
};

it('explains the reason of a failed and of a waiting job', () => {
  const { rerender } = render(<JobSummary job={{ ...job, last_error: 'internal_error' }} />);
  expect(screen.getByText(/^An unexpected error interrupted the job\./)).toBeVisible();
  // While a job waits, the reason to wait counts, and not the failure of an earlier attempt.
  rerender(<JobSummary job={{ ...job, state: 'waiting', last_error: 'internal_error',
    wait_reason: 'another_investigation_running' }} />);
  expect(screen.getByText(/^Another investigation is using the model\./)).toBeVisible();
  expect(screen.queryByText(/unexpected error/)).toBeNull();
});

it('shows the code of an unknown reason instead of a guess', () => {
  render(<JobSummary job={{ ...job, last_error: 'new_reason\u202e' }} />);
  expect(screen.getByText(/^No description is available for the reason “new_reason⟦U\+202E⟧”\./)).toBeVisible();
  expect(reason('scan_failed')).toBe('Semgrep could not complete the scan.');
  expect(label('scan')).toBe('scan');
});
