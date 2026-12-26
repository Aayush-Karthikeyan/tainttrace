import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ReviewForm } from '@/components/review-form';
import { ApiError, api, type Schema } from '@/lib/api';

const { pending } = vi.hoisted(() => ({ pending: new Map<string, Schema['ReviewIn']>() }));
vi.mock('@/components/shell', () => ({ useWorkspace: () => ({ pendingReviews: pending }) }));

const report: Schema['InvestigationOut'] = {
  id: 'case-id', project: 'demo', state: 'awaiting_review', next_step: 'await_review', disposition: 'PENDING',
  revision: 4, wait_reason: null, failure_reason: null, blocked_reason: null,
  finding: null, source_current: true, missing_code: [], evidence: [], recommendation: null, guard: null,
  model: null, history: [],
};

function fillForm() {
  fireEvent.click(screen.getByRole('radio', { name: 'Retain' }));
  fireEvent.change(screen.getByLabelText('Rationale'), { target: { value: '  Examined the source. ' } });
  fireEvent.change(screen.getByLabelText(/Reviewer label/), { target: { value: ' Fixture reviewer ' } });
}

describe('human decisions', () => {
  beforeEach(() => {
    pending.clear();
    sessionStorage.clear();
    vi.restoreAllMocks();
  });

  it('requires an explicit action and a rationale, and disables stale decisions', () => {
    const { rerender } = render(<ReviewForm report={report} available refresh={vi.fn()} />);
    expect(screen.getByRole('button', { name: 'Record decision' })).toBeDisabled();
    fillForm();
    expect(screen.getByRole('button', { name: 'Record decision' })).toBeEnabled();
    rerender(<ReviewForm report={{ ...report, source_current: false }} available refresh={vi.fn()} />);
    expect(screen.getByRole('button', { name: 'Record decision' })).toBeDisabled();
    rerender(<ReviewForm report={{ ...report, state: 'blocked' }} available refresh={vi.fn()} />);
    expect(screen.queryByRole('button', { name: 'Record decision' })).not.toBeInTheDocument();
  });

  it('preserves request ID and revision after an uncertain submission', async () => {
    const submit = vi.spyOn(api, 'review').mockRejectedValueOnce(new ApiError(0, 'connection_lost', 'Lost connection.'))
      .mockResolvedValueOnce({ ...report, disposition: 'RETAINED' });
    const refresh = vi.fn();
    render(<ReviewForm report={report} available refresh={refresh} />);
    fillForm();
    await act(async () => fireEvent.click(screen.getByRole('button', { name: 'Record decision' })));
    expect(await screen.findByRole('alert')).toHaveTextContent('Lost connection.');
    const first = submit.mock.calls[0]?.[1];
    expect(first).toMatchObject({ request_id: expect.any(String), revision: 4, action: 'retain',
      rationale: 'Examined the source.', reviewer: 'Fixture reviewer' });
    await act(async () => fireEvent.click(screen.getByRole('button', { name: 'Retry same decision' })));
    await waitFor(() => expect(submit.mock.calls[1]?.[1]).toEqual(first));
    await waitFor(() => expect(refresh).toHaveBeenCalledTimes(1));
    expect(pending.size).toBe(0);
  });

  it('refreshes after a conflict without resubmitting the decision', async () => {
    const submit = vi.spyOn(api, 'review').mockRejectedValue(new ApiError(409, 'conflict', 'Revision expired.'));
    const refresh = vi.fn();
    render(<ReviewForm report={report} available refresh={refresh} />);
    fillForm();
    await act(async () => fireEvent.click(screen.getByRole('button', { name: 'Record decision' })));
    await waitFor(() => expect(refresh).toHaveBeenCalledTimes(1));
    expect(submit).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole('button', { name: 'Retry same decision' })).not.toBeInTheDocument();
    expect(screen.getByRole('alert')).toHaveTextContent('Revision expired.');
  });

  it('requires a new selection after recovering a recorded request', () => {
    pending.set(report.id, { request_id: 'already-recorded', revision: 4, action: 'defer',
      rationale: 'Previously selected.', reviewer: null });
    const recorded = { ...report, revision: 5, history: [{
      action: 'defer', outcome: 'deferred', rationale: 'Previously selected.', request_id: 'already-recorded',
      revision: 4, reviewer: null, recorded_at: '2026-12-26T00:00:00Z',
    }] } satisfies Schema['InvestigationOut'];
    render(<ReviewForm report={recorded} available refresh={vi.fn()} />);
    expect(screen.getByRole('status')).toHaveTextContent('recorded in the history');
    expect(screen.queryByRole('button', { name: 'Record decision' })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Start another decision' }));
    expect(screen.getByRole('radio', { name: 'Defer' })).not.toBeChecked();
    expect(screen.getByLabelText('Rationale')).toHaveValue('');
    expect(screen.getByRole('button', { name: 'Record decision' })).toBeDisabled();
  });
});
