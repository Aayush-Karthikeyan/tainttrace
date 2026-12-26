'use client';

import { type FormEvent, useEffect, useRef, useState } from 'react';
import { ApiError, api, type Schema } from '@/lib/api';
import { label, visibleText } from '@/lib/presentation';
import { fingerprint, readReceipt, saveReceipt } from '@/lib/review-receipt';
import { useWorkspace } from './shell';
import { Failure, Panel } from './ui';

type Decision = Schema['ReviewIn'];
const actions = ['retain', 'dismiss', 'defer'] as const;

export function ReviewForm({ report, available, refresh }: {
  report: Schema['InvestigationOut']; available: boolean; refresh: () => void;
}) {
  const { pendingReviews } = useWorkspace();
  const id = report.id;
  const saved = pendingReviews.get(id);
  const [action, setAction] = useState<Decision['action'] | ''>(saved?.action ?? '');
  const [rationale, setRationale] = useState(saved?.rationale ?? '');
  const [reviewer, setReviewer] = useState(saved?.reviewer ?? '');
  const [error, setError] = useState<unknown>();
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  const [retry, setRetry] = useState(saved);
  const [receipt, setReceipt] = useState(() => readReceipt(id));
  const dialog = useRef<HTMLDialogElement>(null);
  const request = useRef<AbortController | null>(null);
  const eligible = available && report.source_current === true && !report.blocked_reason && report.state === 'awaiting_review';
  const pendingId = retry?.request_id ?? receipt?.requestId;
  const alreadyRecorded = !!pendingId && report.history.some((event) => event.request_id === pendingId);
  const protectedRetry = retry && !alreadyRecorded ? retry : undefined;
  const restoring = receipt && !retry && !alreadyRecorded ? receipt : undefined;
  const canSend = eligible && (!restoring || restoring.revision === report.revision);

  useEffect(() => () => request.current?.abort(), []);
  useEffect(() => {
    if (alreadyRecorded) {
      pendingReviews.delete(id);
      saveReceipt(id);
    }
  }, [alreadyRecorded, id, pendingReviews]);

  async function send(submission: Decision) {
    if (request.current || !eligible) return;
    const abort = new AbortController();
    request.current = abort;
    setBusy(true);
    setError(undefined);
    setNotice('');
    try {
      const hash = await fingerprint(submission);
      if (abort.signal.aborted) return;
      if (restoring && hash !== restoring.fingerprint) {
        setError(new ApiError(0, 'different_decision', 'The action, rationale, or reviewer label differs from the earlier submission.'));
        return;
      }
      const nextReceipt = { requestId: submission.request_id, revision: submission.revision, fingerprint: hash };
      saveReceipt(id, nextReceipt);
      setReceipt(nextReceipt);
      pendingReviews.set(id, submission);
      setRetry(submission);
      const updated = await api.review(id, submission, abort.signal);
      pendingReviews.delete(id);
      saveReceipt(id);
      if (abort.signal.aborted) return;
      setRetry(undefined);
      setReceipt(undefined);
      setAction('');
      setRationale('');
      setNotice(updated.disposition === 'PENDING' ? 'Deferral recorded.' : 'Human decision recorded.');
      refresh();
    } catch (cause) {
      if (abort.signal.aborted) return;
      if (cause instanceof ApiError && cause.status >= 400 && cause.status < 500 && cause.status !== 401) {
        pendingReviews.delete(id);
        saveReceipt(id);
        setRetry(undefined);
        setReceipt(undefined);
        if (cause.status === 409) {
          setAction('');
          setNotice('The case is being refreshed. Review the current evidence before making another decision.');
          refresh();
        }
      }
      setError(cause);
    } finally {
      request.current = null;
      if (!abort.signal.aborted) setBusy(false);
    }
  }

  function submitNew() {
    if (!action || !rationale.trim() || !canSend || protectedRetry) return;
    void send({ request_id: restoring?.requestId ?? crypto.randomUUID(), revision: report.revision, action, rationale: rationale.trim(),
      reviewer: reviewer.trim() || null });
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!action || !rationale.trim() || !canSend || busy || protectedRetry) return;
    if (action === 'dismiss') {
      dialog.current?.showModal();
    } else {
      submitNew();
    }
  }

  function abandonRetry() {
    pendingReviews.delete(id);
    saveReceipt(id);
    setRetry(undefined);
    setReceipt(undefined);
    setAction('');
    setRationale('');
    setError(undefined);
    setNotice('Check the recorded history before starting a new decision.');
    refresh();
  }

  return <Panel id="human-decision" title="Human decision">
    {report.disposition === 'RETAINED' || report.disposition === 'DISMISSED' ? (
      <p className="notice">Final human decision: {report.disposition === 'RETAINED' ? 'Retained' : 'Dismissed'}.</p>
    ) : !eligible && <p>Decisions are available when the investigation is ready and its current source is verified.</p>}
    {notice && <p role="status" className="notice">{notice}</p>}
    {alreadyRecorded && <div className="notice">
      <p role="status">The earlier submission is recorded in the history.</p>
      {report.state === 'awaiting_review' && <button className="button secondary" type="button"
        disabled={!eligible} onClick={() => {
          setRetry(undefined);
          setReceipt(undefined);
          setAction('');
          setRationale('');
          setError(undefined);
        }}>Start another decision</button>}
    </div>}
    {error !== undefined && !alreadyRecorded && <Failure error={error} />}
    {restoring && <div className="notice warning">
      <p>{restoring.revision === report.revision
        ? 'An earlier decision may still be pending. To retry, enter the same action, rationale, and reviewer label.'
        : 'The case revision changed. Check the history before clearing the earlier submission.'}</p>
      <button type="button" className="button secondary" onClick={abandonRetry}>Clear pending submission</button>
    </div>}
    {protectedRetry ? <>
      {!busy && <div className="notice warning">
        <p>The earlier submission has an uncertain outcome. Refresh the case or retry the same request.</p>
        <div className="actions">
          <button type="button" className="button primary" disabled={!eligible || protectedRetry.revision !== report.revision}
            onClick={() => { void send(protectedRetry); }}>Retry same decision</button>
          <button type="button" className="button secondary" onClick={abandonRetry}>Clear pending submission</button>
        </div>
      </div>}
      {busy && <p role="status">Saving decision…</p>}
    </> : !alreadyRecorded && report.state === 'awaiting_review' && <form className="review-form" onSubmit={submit} aria-busy={busy}>
      <fieldset disabled={!canSend || busy}>
        <legend>Choose a decision</legend>
        <div className="actions">{actions.map((value) => <label className="radio" key={value}>
          <input type="radio" name="review-action" value={value} required checked={value === action}
            onChange={() => setAction(value)} />{label(value)}
        </label>)}</div>
      </fieldset>
      <div className="field">
        <label htmlFor="decision-rationale">Rationale</label>
        <textarea id="decision-rationale" value={rationale} onChange={(event) => setRationale(event.target.value)}
          rows={4} required maxLength={1000} disabled={!canSend || busy} />
      </div>
      <div className="field">
        <label htmlFor="reviewer">Reviewer label (optional)</label>
        <input id="reviewer" maxLength={80} value={reviewer} aria-describedby="reviewer-help"
          onChange={(event) => setReviewer(event.target.value)} disabled={!canSend || busy} />
        <p id="reviewer-help" className="help">This label is supplied by you. The application does not verify your identity.</p>
      </div>
      <button type="submit" className="button primary" disabled={!canSend || busy || !action || !rationale.trim()}>
        {busy ? 'Saving…' : restoring ? 'Retry same decision' : 'Record decision'}
      </button>
    </form>}
    <dialog ref={dialog} aria-labelledby="dismiss-title" aria-describedby="dismiss-description">
      <h2 id="dismiss-title">Dismiss this finding?</h2>
      <p id="dismiss-description">This closes the investigation with your recorded rationale.</p>
      <p className="rationale">{visibleText(rationale)}</p>
      <div className="actions">
        <button className="button secondary" type="button" autoFocus onClick={() => dialog.current?.close()}>Cancel</button>
        <button className="button primary" type="button" onClick={() => {
          dialog.current?.close();
          submitNew();
        }}>Confirm dismissal</button>
      </div>
    </dialog>
  </Panel>;
}
