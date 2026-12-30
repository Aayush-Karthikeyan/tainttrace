'use client';

import { ArrowLeft, RefreshCw } from 'lucide-react';
import Link from 'next/link';
import { useCallback, useEffect, useRef, useState } from 'react';
import { api, type Schema } from '@/lib/api';
import { activeCase, label, lineRange, reason, shortId, time, visibleText } from '@/lib/presentation';
import { useResource } from '@/lib/use-resource';
import { ReviewForm } from './review-form';
import { Badge, Failure, Heading, Loading, Panel } from './ui';

type Case = Schema['InvestigationOut'];
type Citation = Schema['CitationOut'];
type Target = { evidenceId: string; line?: number };
const watchCase = (investigation: Case) => activeCase(investigation.state);

export function Investigation({ id }: { id: string }) {
  const load = useCallback((signal: AbortSignal) => api.investigation(id, signal), [id]);
  const investigation = useResource(load, watchCase, id);
  const lastReport = investigation.data;
  const report = investigation.error !== undefined && lastReport
    ? { ...lastReport, source_current: null, evidence: null, recommendation: null, guard: null, model: null, missing_code: null }
    : lastReport;
  const back = report ? '/?' + new URLSearchParams({ project: report.project }).toString() : '/';
  const [target, setTarget] = useState<Target>();
  const refresh = investigation.refresh;
  useEffect(() => {
    const onVisible = () => { if (document.visibilityState === 'visible') refresh(); };
    document.addEventListener('visibilitychange', onVisible);
    return () => document.removeEventListener('visibilitychange', onVisible);
  }, [refresh]);

  return <>
    <div className="breadcrumb">
      <ArrowLeft size={15} aria-hidden="true" /><Link href={back} prefetch={false}>Findings queue</Link>
    </div>
    <Heading section="Investigation" title={'Case ' + shortId(id)}>
      Review the scanner alert and source evidence before recording a decision.
    </Heading>
    <div className="actions">
      {report && <Badge state={report.state} />}
      <button className="button secondary" type="button" onClick={investigation.refresh} disabled={investigation.loading}>
        <RefreshCw size={15} aria-hidden="true" />Refresh investigation
      </button>
      <span className="sr-only" role="status">
        {report && 'Investigation status ' + label(report.state)}
      </span>
    </div>

    {investigation.error !== undefined && <Failure error={investigation.error} retry={investigation.refresh} />}
    {!report && investigation.loading && <Loading>Loading investigation…</Loading>}
    {report && <>
      {report.wait_reason && <div className="notice warning"><p>{reason(report.wait_reason)}</p></div>}
      {report.failure_reason && <div className="notice danger"><p>{reason(report.failure_reason)}</p></div>}
      {report.blocked_reason && <div className="notice danger"><p>{visibleText(report.blocked_reason)}</p></div>}
      <ScannerAlert report={report} />
      <MissingEvidence report={report} />
      <Evidence report={report} target={target} select={setTarget} />
      <Recommendation report={report} select={setTarget} />
      <ReviewForm report={report} available={investigation.error === undefined && !investigation.loading}
        refresh={investigation.refresh} />
      <History report={report} />
    </>}
  </>;
}

function ScannerAlert({ report }: { report: Case }) {
  const finding = report.finding;
  return <Panel id="scanner-alert" title="Scanner alert">
    {finding ? <>
      <dl className="keyvals">
        <div><dt>Rule ID</dt><dd><code>{visibleText(finding.rule_id)}</code></dd></div>
        <div><dt>Weakness under review</dt><dd>CWE-89 · SQL injection</dd></div>
        <div><dt>Scanner severity</dt><dd>{visibleText(finding.severity)}</dd></div>
        <div><dt>Reported lines</dt><dd>{lineRange(finding.start_line, finding.end_line)}</dd></div>
        <div className="col-span-full"><dt>Relative file path from the scanner</dt><dd><code>{visibleText(finding.path)}</code></dd></div>
      </dl>
      {finding.message && <p className="explanation">{visibleText(finding.message)}</p>}
      <p className="help">A scanner match is an alert that requires review.</p>
    </> : <p>The scanner record is unavailable for this case.</p>}
  </Panel>;
}

export function MissingEvidence({ report }: { report: Case }) {
  const collecting = activeCase(report.state) && (report.next_step === 'collect_evidence' || report.evidence === null);
  return <Panel id="missing-evidence" title="Missing evidence">
    {report.source_current === false ? <p className="notice warning">The project source has changed or cannot be verified. Its previous evidence and recommendation are unavailable. Review history is preserved below.</p>
      : collecting ? <p>Evidence collection is in progress.</p>
      : !report.evidence?.length ? <>
        {!!report.missing_code?.length && <ul className="list-disc space-y-1 pl-5">
          {report.missing_code.map((gap, index) => <li key={index}>{visibleText(gap)}</li>)}
        </ul>}
        <p>The reported method is unavailable. A recommendation cannot be supported without source evidence.</p>
      </>
      : report.missing_code?.length ? <>
        <ul className="list-disc space-y-1 pl-5">
          {report.missing_code.map((gap, index) => <li key={index}>{visibleText(gap)}</li>)}
        </ul>
        <p>Missing code can change how the query behaves and make the recommendation unsupported.</p>
      </> : <p>No missing code was detected in the collected evidence. Other relevant code may still exist.</p>}
  </Panel>;
}

function renderSource(text: string, citations: Citation[]) {
  const ranges = citations.flatMap((citation) => citation.start_column !== null && citation.end_column !== null
    ? [{ start: citation.start_column - 1, end: citation.end_column }] : []).sort((a, b) => a.start - b.start);
  const chars = Array.from(text);
  let index = 0;
  const pieces = [];
  for (const range of ranges) {
    if (range.end <= index) continue;
    const start = Math.max(index, range.start);
    if (start > index) pieces.push(visibleText(chars.slice(index, start).join('').replaceAll('\t', '⟦U+0009⟧')));
    pieces.push(<mark key={start}>{visibleText(chars.slice(start, range.end).join('').replaceAll('\t', '⟦U+0009⟧'))}</mark>);
    index = range.end;
  }
  pieces.push(visibleText(chars.slice(index).join('').replaceAll('\t', '⟦U+0009⟧')));
  return pieces;
}

export function Evidence({ report, target, select }: {
  report: Case; target?: Target; select: (target: Target) => void;
}) {
  const records = report.source_current === true ? report.evidence : null;
  const current = records?.find((record) => record.evidence_id === target?.evidenceId) ?? records?.[0];
  const citations = report.recommendation?.citations ?? [];
  const citer = report.model?.scripted ? 'Rule' : 'Model'; // The container demonstration has no model.
  const selectedLine = useRef<HTMLLIElement>(null);
  useEffect(() => {
    if (target?.line !== undefined && selectedLine.current) {
      selectedLine.current.focus({ preventScroll: true });
      selectedLine.current.scrollIntoView({ block: 'nearest', inline: 'nearest' });
    }
  }, [target]);

  return <Panel id="source-evidence" title="Source evidence viewer">
    {!current ? <p>{activeCase(report.state) ? 'Source appears here as it is collected.' : 'Current source evidence is unavailable.'}</p> : <>
      <div className="toolbar">
        <div className="field">
          <label htmlFor="evidence-record">Evidence record</label>
          <select id="evidence-record" value={current.evidence_id}
            onChange={(event) => select({ evidenceId: event.target.value })}>
            {records?.map((record) => <option key={record.evidence_id} value={record.evidence_id}>
              {record.kind === 'helper' ? 'Helper method' : 'Reported method'} · {visibleText(record.path)} · {record.evidence_id}
            </option>)}
          </select>
        </div>
        <div className="legend">
          <span><i className="scanner" aria-hidden="true" />S · Scanner-reported line</span>
          <span><i className="model" aria-hidden="true" />{citer[0]} · {citer}-cited line</span>
        </div>
      </div>
      <p className="help">Unusual whitespace and control characters appear as Unicode codes.</p>
      <div className="code-scroll" tabIndex={0} role="region" aria-label="Source code with original line numbers">
        <ol className="code-list">
          {current.lines.map((line) => {
            const chosen = current.evidence_id === target?.evidenceId && line.number === target.line;
            const quotes = citations.filter((citation) => citation.evidence_id === current.evidence_id && citation.line === line.number);
            return <li key={line.number} ref={chosen ? selectedLine : undefined} tabIndex={-1}
              className={'code-line' + (line.alert ? ' scanner-line' : '') + (line.quoted ? ' model-line' : '')}>
              <span className="number"><span className="sr-only">Line </span>{line.number}</span>
              <span className="markers"><span aria-hidden="true">{line.alert && 'S '}{line.quoted && citer[0]}</span>
                <span className="sr-only">{line.alert && 'Scanner-reported. '}{line.quoted && citer + '-cited.'}</span></span>
              <code dir="ltr">{renderSource(line.text, quotes)}</code>
            </li>;
          })}
        </ol>
      </div>
    </>}
  </Panel>;
}

const outcomes: Record<Schema['RecommendationOut']['verdict'], string> = {
  TRUE_POSITIVE: 'AI recommendation — likely vulnerable',
  FALSE_POSITIVE: 'AI recommendation — likely false alarm',
  NEEDS_REVIEW: 'No decisive AI recommendation',
};

const supportedReasons = new Set(['supported', 'proposal_requires_review', 'dismissal_requires_deterministic_guard']);
const supportMessages: Record<string, string> = {
  invalid_citation: 'At least one quotation failed source validation.',
  unknown_evidence_id: 'The model cited an evidence record that was not collected.',
  quote_not_on_line: 'At least one quotation does not appear on the cited line.',
  no_supporting_citation: 'The model did not supply a supporting quotation.',
  no_relevant_citation: 'The quotations do not support the recommendation at a relevant location.',
  insufficient_citation: 'The recommendation lacks a supporting quotation at the scanner location.',
  incomplete_evidence: 'Evidence that could affect the recommendation is missing.',
  model_requested_review: 'The model requested human review.',
};

export function Recommendation({ report, select }: { report: Case; select: (target: Target) => void }) {
  const recommendation = report.source_current === true ? report.recommendation : null;
  const guard = report.source_current === true ? report.guard : null;
  const sourceChanged = report.source_current === false;
  const support = recommendation?.support;
  const supported = support !== undefined && support !== null && supportedReasons.has(support);
  const scripted = report.model?.scripted === true;
  return <Panel id="recommendation" title={scripted ? 'Scripted demonstration answer' : 'AI recommendation'}>
    {sourceChanged ? <p>Recommendation and guard results are unavailable because the current source could not be verified.</p> : <>
      {recommendation ? <>
        <h3>{scripted ? outcomes[recommendation.verdict].replace('AI recommendation', 'Scripted answer') : outcomes[recommendation.verdict]}</h3>
        {scripted && <p className="notice warning">No AI model produced this answer. A fixed rule quoted the reported line.</p>}
        <p className="explanation">{visibleText(recommendation.explanation)}</p>
        <p className={supported ? 'notice' : 'notice warning'}>
          {supported ? 'Evidence checks passed. The conclusion still requires human review.'
            : support ? (supportMessages[support] ?? 'The recommendation did not pass the evidence checks.')
            : 'Evidence support checks have yet to finish.'}
        </p>
      </> : <p>{activeCase(report.state) ? 'No recommendation is available yet.' : 'No decisive AI recommendation.'}</p>}
      {report.model && <dl className="keyvals">
        <div><dt>{scripted ? 'Answer source' : 'Model'}</dt><dd><code>{visibleText(report.model.name)}</code></dd></div>
        {!scripted && report.model.seconds !== null && <div><dt>Inference time</dt><dd>{report.model.seconds.toFixed(1)} s</dd></div>}
        {!scripted && <div className="col-span-full"><dt>Model digest</dt><dd><code>{visibleText(report.model.digest)}</code></dd></div>}
      </dl>}
      {recommendation && <div className="grid gap-2">
        <h3>Citations</h3>
        {recommendation.citations.length ? <ol className="citations">
          {recommendation.citations.map((citation, index) => {
            const exists = report.evidence?.some((record) => record.evidence_id === citation.evidence_id &&
              record.lines.some((line) => line.number === citation.line));
            return <li key={index}>
              <header><Badge state={citation.state} /><span className="help">Line {citation.line}</span>
                {citation.start_column !== null && citation.end_column !== null &&
                  <span className="help">Columns {lineRange(citation.start_column, citation.end_column)}</span>}
              </header>
              <code className="quote">{visibleText(citation.quote)}</code>
              {citation.original_text !== null && citation.original_text !== citation.quote &&
                <div className="mt-2"><span className="help">Original source</span>
                  <code className="quote">{visibleText(citation.original_text)}</code></div>}
              {exists && <button type="button" className="button secondary mt-2"
                onClick={() => select({ evidenceId: citation.evidence_id, line: citation.line })}>Go to source line {citation.line}</button>}
            </li>;
          })}
        </ol> : <p className="muted">No citation checks are available.</p>}
      </div>}
      <div className="panel">
        <h3>Deterministic guard</h3>
        {guard ? <p>{guard.verdict === 'FALSE_POSITIVE' ? 'Matches the fixed-text rule.' : 'Requires human review.'}
          {' '}<code>{visibleText(guard.reason)}</code></p> : <p>The guard result is unavailable.</p>}
      </div>
    </>}
  </Panel>;
}

function History({ report }: { report: Case }) {
  return <Panel id="review-history" title="Review history">
    {!report.history.length ? <p>No decisions have been recorded.</p>
      : <ol className="history">{report.history.map((event) => <li key={event.request_id}>
        <header><strong>{label(event.outcome)}</strong><span className="muted">· {label(event.action)}</span>
          <time className="help" dateTime={event.recorded_at}>{time(event.recorded_at)}</time></header>
        <p className="help">Reviewer label: {event.reviewer ? visibleText(event.reviewer) : 'None supplied'}</p>
        <p className="rationale">{visibleText(event.rationale)}</p>
      </li>)}</ol>}
  </Panel>;
}
