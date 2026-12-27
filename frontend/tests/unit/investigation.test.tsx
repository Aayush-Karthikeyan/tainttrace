import { fireEvent, render, screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { Evidence, MissingEvidence, Recommendation } from '@/components/investigation';
import type { Schema } from '@/lib/api';

export const base: Schema['InvestigationOut'] = {
  id: 'fixture-case', project: 'demo', state: 'awaiting_review', next_step: 'await_review',
  disposition: 'PENDING', revision: 0, wait_reason: null, failure_reason: null, blocked_reason: null,
  finding: null, source_current: true, missing_code: [], history: [], guard: null,
  model: { name: 'gpt-oss:20b', digest: 'fixture-digest', seconds: 0.2, scripted: false },
  evidence: [{
    evidence_id: 'E1', kind: 'reported method', path: 'Sample.java',
    lines: [{ number: 41, text: '<source-fixture>\u202e', alert: true, quoted: true }],
  }],
  recommendation: {
    verdict: 'TRUE_POSITIVE', label: 'Likely vulnerable', explanation: '<model-fixture>\u200B',
    note: '', support: 'invalid_citation',
    citations: [
      { evidence_id: 'E1', line: 41, quote: 'source', state: 'matches_source',
        original_text: 'source', start_column: 2, end_column: 7 },
      { evidence_id: 'E1', line: 41, quote: 'masked', state: 'matches_after_redaction',
        original_text: 'source', start_column: 2, end_column: 7 },
      { evidence_id: 'unknown', line: 8, quote: 'missing', state: 'does_not_match',
        original_text: null, start_column: null, end_column: null },
    ],
  },
};

describe('evidence and recommendations', () => {
  it('renders source and model output as text, and distinguishes scanner and model lines', () => {
    const select = vi.fn();
    const { container } = render(<><Evidence report={base} select={select} />
      <Recommendation report={base} select={select} /></>);
    expect(screen.getByText('AI recommendation — likely vulnerable')).toBeVisible();
    expect(screen.getByText('Matches source')).toBeVisible();
    expect(screen.getByText('Matches after redaction')).toBeVisible();
    expect(screen.getByText('Does not match')).toBeVisible();
    const viewer = screen.getByRole('region', { name: 'Source code with original line numbers' });
    expect(viewer).toHaveTextContent('<source-fixture>⟦U+202E⟧');
    expect(viewer).toHaveTextContent('Scanner-reported. Model-cited.');
    expect(screen.getByText('<model-fixture>⟦U+200B⟧')).toBeVisible();
    expect(container.querySelector('source-fixture, model-fixture')).toBeNull();
    fireEvent.click(screen.getAllByRole('button', { name: 'Go to source line 41' })[0]);
    expect(select).toHaveBeenCalledWith({ evidenceId: 'E1', line: 41 });
    expect(within(viewer).getByText('41', { exact: false })).toBeVisible();
  });

  it.each([
    ['FALSE_POSITIVE', 'AI recommendation — likely false alarm'],
    ['NEEDS_REVIEW', 'No decisive AI recommendation'],
  ] as const)('uses the model wording for %s', (verdict, title) => {
    render(<Recommendation report={{ ...base, recommendation: { ...base.recommendation!, verdict } }} select={vi.fn()} />);
    expect(screen.getByRole('heading', { name: title })).toBeVisible();
  });

  it('never presents a scripted answer as the work of a model', () => {
    const report = { ...base, model: { name: 'scripted-demonstration', digest: 'not-a-model', seconds: 3, scripted: true } };
    const { container } = render(<><Evidence report={report} select={vi.fn()} />
      <Recommendation report={report} select={vi.fn()} /></>);
    expect(screen.getByRole('heading', { name: 'Scripted demonstration answer' })).toBeVisible();
    expect(screen.getByRole('heading', { name: 'Scripted answer — likely vulnerable' })).toBeVisible();
    expect(screen.getByText(/No AI model produced this answer/)).toBeVisible();
    expect(screen.getByText('R · Rule-cited line')).toBeVisible();
    expect(container).not.toHaveTextContent(/AI recommendation|Model-cited|digest|Inference/);
  });

  it('keeps source, guard and model text hidden when the source is stale', () => {
    const report = { ...base, source_current: false };
    render(<><MissingEvidence report={report} /><Evidence report={report} select={vi.fn()} />
      <Recommendation report={report} select={vi.fn()} /></>);
    expect(screen.getByText(/previous evidence and recommendation are unavailable/)).toBeVisible();
    expect(screen.queryByText('Matches after redaction')).not.toBeInTheDocument();
    expect(screen.queryByText(/source-fixture/)).not.toBeInTheDocument();
  });

  it('distinguishes collection, gaps, unavailable source and no detected gaps', () => {
    const { rerender } = render(<MissingEvidence report={{ ...base, state: 'queued', evidence: null }} />);
    expect(screen.getByText(/collection is in progress/)).toBeVisible();
    rerender(<MissingEvidence report={{ ...base, missing_code: ['Helper A is unavailable', 'Helper B is unavailable'] }} />);
    expect(screen.getByText('Helper A is unavailable')).toBeVisible();
    expect(screen.getByText('Helper B is unavailable')).toBeVisible();
    rerender(<MissingEvidence report={{ ...base, evidence: null }} />);
    expect(screen.getByText(/reported method is unavailable/)).toBeVisible();
    rerender(<MissingEvidence report={base} />);
    expect(screen.getByText(/No missing code was detected/)).toBeVisible();
  });
});
