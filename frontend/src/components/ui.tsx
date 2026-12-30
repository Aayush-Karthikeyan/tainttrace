import { AlertCircle, ChevronLeft, ChevronRight, Clock3, LoaderCircle } from 'lucide-react';
import type { ReactNode } from 'react';
import { activeJob, label, reason, shortId, time } from '@/lib/presentation';
import { message, type Schema } from '@/lib/api';

export function Heading({ section, title, children }: { section: string; title: string; children?: ReactNode }) {
  return (
    <header className="page-heading">
      <div className="eyebrow">{section}</div>
      <h1>{title}</h1>
      {children && <p>{children}</p>}
    </header>
  );
}

export function Panel({
  id, title, children, className = '',
}: { id: string; title: string; children: ReactNode; className?: string }) {
  return (
    <section className={'panel ' + className} aria-labelledby={id}>
      <h2 id={id}>{title}</h2>
      {children}
    </section>
  );
}

export function Failure({ error, retry }: { error: unknown; retry?: () => void }) {
  return (
    <div className="notice danger">
      <p role="alert"><AlertCircle size={17} aria-hidden="true" />{message(error)}</p>
      {retry && <button className="button secondary" type="button" onClick={retry}>Retry</button>}
    </div>
  );
}

export function Loading({ children }: { children: ReactNode }) {
  return <p className="loading" role="status"><LoaderCircle size={17} aria-hidden="true" />{children}</p>;
}

export function Badge({ state }: { state: string }) {
  const tone = state === 'failed' || state === 'blocked' || state === 'does_not_match' ? 'bad'
    : state === 'waiting' || state === 'awaiting_review' || state === 'matches_after_redaction' ? 'warn'
    : ['done', 'ready', 'closed', 'matches_source'].includes(state) ? 'good'
    : activeJob(state) || state === 'in_progress' ? 'live' : 'neutral';
  return <span className={'badge ' + tone}><span aria-hidden="true" />{label(state)}</span>;
}

export function Pagination({ name, page, previous, next }: {
  name: string; page: number; previous?: () => void; next?: () => void;
}) {
  return (
    <nav className="pagination" aria-label={name}>
      <span>Page {page}</span>
      <button className="button secondary" type="button" onClick={previous} disabled={!previous}>
        <ChevronLeft size={15} aria-hidden="true" />Previous
      </button>
      <button className="button secondary" type="button" onClick={next} disabled={!next}>
        Next<ChevronRight size={15} aria-hidden="true" />
      </button>
    </nav>
  );
}

export function JobSummary({ job }: { job: Schema['JobOut'] }) {
  return (
    <div className="job-summary">
      <div className="job-title"><Badge state={job.state} /><strong>{label(job.kind)}</strong> <code>{shortId(job.id)}</code></div>
      <div className="job-time"><Clock3 size={14} aria-hidden="true" /><time dateTime={job.updated_at}>{time(job.updated_at)}</time></div>
      {(job.wait_reason || job.last_error) && <p>{reason(job.wait_reason || job.last_error || '')}</p>}
    </div>
  );
}
