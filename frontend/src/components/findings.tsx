'use client';

import { FileUp, Radar, RefreshCw } from 'lucide-react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { type FormEvent, useCallback, useEffect, useRef, useState, useTransition } from 'react';
import { api, type Schema } from '@/lib/api';
import { maxImportBytes } from '@/lib/loopback';
import { activeCase, activeJob, lineRange, shortId, visibleText } from '@/lib/presentation';
import { useResource } from '@/lib/use-resource';
import { useWorkspace } from './shell';
import { Badge, Failure, Heading, JobSummary, Loading, Pagination, Panel } from './ui';

const activeFindings = (page: Schema['FindingPage']) => page.items.some((item) => item.active_job
  ? activeJob(item.active_job.state) : !!item.latest_state && activeCase(item.latest_state));
const activeJobs = (page: Schema['JobPage']) => page.items.some((job) => activeJob(job.state));
const watchJob = (job: Schema['JobOut']) => activeJob(job.state);
const caseHref = (id: string) => '/investigations/' + encodeURIComponent(id);
const projectHref = (key: string, job?: string) => '/?' + new URLSearchParams(
  job ? { project: key, job } : { project: key },
).toString();

export function Findings({ project, jobId }: { project?: string; jobId?: string }) {
  const { projects } = useWorkspace();
  const router = useRouter();
  // Until the page has changed, an action would still use the previous project.
  const [switching, startSwitch] = useTransition();
  const selected = projects.find((item) => item.key === project) ?? projects[0];

  return (
    <>
      <Heading section="Investigation workspace" title="Findings queue">
        Scan an authorized Java project or import a Semgrep report. Open a finding to review the evidence.
      </Heading>
      {selected ? <>
        <div className="toolbar">
          <div className="field project-picker">
            <label htmlFor="project">Authorized project</label>
            <select id="project" value={selected.key} onChange={(event) => {
              const { value } = event.target;
              startSwitch(() => router.push(projectHref(value)));
            }}>
              {projects.map((item) => <option key={item.key} value={item.key}>{visibleText(item.label)}</option>)}
            </select>
          </div>
        </div>
        <ProjectQueue key={selected.key} project={selected.key} jobId={jobId} switching={switching} />
      </> : (
        <Panel id="no-projects" title="No authorized projects">
          <p>Add a Java source directory to <code>.local/app/projects.json</code> and restart the API and worker.</p>
        </Panel>
      )}
    </>
  );
}

function usePages() {
  const [pages, setPages] = useState<(string | null)[]>([null]);
  return {
    page: pages.length,
    cursor: pages.at(-1) ?? null,
    first: () => setPages([null]),
    previous: pages.length > 1 ? () => setPages((current) => current.slice(0, -1)) : undefined,
    move: (cursor: string) => setPages((current) => [...current, cursor]),
  };
}

function ProjectQueue({ project, jobId, switching }: { project: string; jobId?: string; switching: boolean }) {
  const router = useRouter();
  const findingPages = usePages();
  const jobPages = usePages();
  const [search, setSearch] = useState('');
  const [severity, setSeverity] = useState('');
  const [state, setState] = useState('');
  const [file, setFile] = useState<File | null>(null);
  const [validation, setValidation] = useState('');
  const [actionError, setActionError] = useState<unknown>();
  const [notice, setNotice] = useState('');
  const [running, setRunning] = useState<string>();
  const activeRequest = useRef<AbortController | null>(null);
  const lastProjectJobs = useRef(new Set<string>());

  const findingCursor = findingPages.cursor;
  const jobCursor = jobPages.cursor;
  const loadFindings = useCallback((signal: AbortSignal) => api.findings(project, findingCursor, signal), [project, findingCursor]);
  const loadJobs = useCallback((signal: AbortSignal) => api.jobs(project, jobCursor, signal), [project, jobCursor]);
  const findings = useResource(loadFindings, activeFindings, findingCursor);
  const jobs = useResource(loadJobs, activeJobs, jobCursor);
  const refreshFindings = findings.refresh;
  const refreshJobs = jobs.refresh;

  useEffect(() => () => activeRequest.current?.abort(), []);

  const jobEntries = jobs.data?.items;
  useEffect(() => {
    if (!jobEntries) return;
    const active = new Set(jobEntries.filter((job) => activeJob(job.state)).map((job) => job.id));
    if (jobEntries.some((job) => job.state === 'done' && lastProjectJobs.current.has(job.id))) refreshFindings();
    lastProjectJobs.current = active;
  }, [jobEntries, refreshFindings]);

  async function queue(name: string, action: (signal: AbortSignal) => Promise<Schema['JobAccepted']>) {
    if (activeRequest.current) return;
    const abort = new AbortController();
    activeRequest.current = abort;
    setRunning(name);
    setActionError(undefined);
    setNotice('');
    try {
      const result = await action(abort.signal);
      if (abort.signal.aborted) return;
      setNotice(result.created ? 'Job added to the queue.' : 'This work already exists. Opened its current status.');
      jobPages.first();
      refreshJobs();
      if (name === 'investigate' && result.job.investigation_id) {
        router.push(caseHref(result.job.investigation_id));
      } else {
        router.replace(projectHref(project, result.job.id), { scroll: false });
      }
    } catch (error) {
      if (!abort.signal.aborted) setActionError(error);
    } finally {
      activeRequest.current = null;
      if (!abort.signal.aborted) setRunning(undefined);
    }
  }

  function importReport(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!file) return;
    if (file.size > maxImportBytes) {
      setValidation('Choose a Semgrep JSON report of 2 MiB or smaller.');
      return;
    }
    void queue('import', (signal) => api.import(project, file, signal));
  }

  const isBusy = !!running || switching;
  const loaded = findings.data?.items ?? [];
  const filtered = loaded.filter((item) => {
    const query = search.trim().toLowerCase();
    const progress = item.active_job?.state ?? item.latest_state ?? 'uninvestigated';
    return (!query || (item.path + ' ' + item.rule_id + ' ' + item.message).toLowerCase().includes(query))
      && (!severity || severity === item.severity) && (!state || state === progress);
  });
  const byScan = Map.groupBy(filtered, (item) => item.scan_id);
  const severities = [...new Set(loaded.map((item) => item.severity))].sort();

  return (
    <>
      <Panel id="scan-import" title="Scan or import">
        <div className="flex flex-wrap items-end gap-x-6 gap-y-3">
          <button className="button primary" type="button" disabled={isBusy}
            onClick={() => { void queue('scan', (signal) => api.scan(project, signal)); }}>
            <Radar size={17} aria-hidden="true" />{running === 'scan' ? 'Queuing…' : 'Scan project'}
          </button>
          <form className="flex flex-wrap items-end gap-2" onSubmit={importReport}>
            <div className="field">
              <label htmlFor="semgrep-report">Semgrep JSON report</label>
              <input id="semgrep-report" type="file" accept=".json,application/json" aria-describedby="report-size"
                aria-invalid={!!validation} onChange={(event) => {
                  const selected = event.target.files?.[0] ?? null;
                  setFile(selected);
                  setValidation(selected && selected.size > maxImportBytes ? 'Choose a report of 2 MiB or smaller.' : '');
                }} />
            </div>
            <button className="button secondary" type="submit" disabled={isBusy || !file || !!validation}>
              <FileUp size={16} aria-hidden="true" />{running === 'import' ? 'Importing…' : 'Import report'}
            </button>
          </form>
        </div>
        <p id="report-size" className="help">Maximum report size 2 MiB.</p>
        {validation && <p className="notice danger" role="alert">{validation}</p>}
        {notice && <p className="notice" role="status">{notice}</p>}
        {actionError !== undefined && <Failure error={actionError} />}
        {jobId && <TrackedJob key={jobId} id={jobId} project={project} onTerminal={refreshFindings} />}
      </Panel>

      <Panel id="findings-list" title="Scanner alerts">
        <div className="toolbar">
          <div className="field search">
            <label htmlFor="findings-search">Search this page</label>
            <input id="findings-search" type="search" value={search} placeholder="File path, rule, or alert text"
              onChange={(event) => setSearch(event.target.value)} />
          </div>
          <div className="field">
            <label htmlFor="severity">Severity on this page</label>
            <select id="severity" value={severity} onChange={(event) => setSeverity(event.target.value)}>
              <option value="">All severities</option>
              {severities.map((item) => <option key={item} value={item}>{visibleText(item)}</option>)}
            </select>
          </div>
          <div className="field">
            <label htmlFor="investigation-state">Investigation status</label>
            <select id="investigation-state" value={state} onChange={(event) => setState(event.target.value)}>
              <option value="">All statuses</option><option value="uninvestigated">Uninvestigated</option>
              <option value="queued">Queued</option><option value="running">Running</option>
              <option value="waiting">Waiting</option><option value="in_progress">In progress</option>
              <option value="awaiting_review">Awaiting review</option><option value="closed">Closed</option>
              <option value="failed">Failed</option><option value="blocked">Blocked</option>
            </select>
          </div>
          <button className="button secondary" type="button" onClick={refreshFindings}>
            <RefreshCw size={15} aria-hidden="true" />Refresh findings
          </button>
        </div>
        {findings.error !== undefined && <Failure error={findings.error} retry={refreshFindings} />}
        {findings.loading && !findings.data && <Loading>Loading scanner alerts…</Loading>}
        {findings.data && <>
          <p className="help">Showing {filtered.length} of {loaded.length} alerts on this page. Filters apply to this page.</p>
          {loaded.length === 0 ? <p>No findings on this page. Run a scan or import a report to begin.</p>
            : filtered.length === 0 ? <p>No findings match these filters.</p>
            : <div className="table-scroll" tabIndex={0} role="region" aria-label="Scanner alert table">
              <table>
                <thead><tr><th scope="col">Relative file and lines</th><th scope="col">Rule</th>
                  <th scope="col">Severity</th><th scope="col">Investigation status</th><th scope="col">Action</th></tr></thead>
                {[...byScan].map(([id, items]) => (
                  <tbody key={id}>
                    <tr className="scan-heading"><th scope="rowgroup" colSpan={5}>
                      {items[0].scan_source === 'local' ? 'Local scan' : 'Imported report'} <span>{shortId(id)}</span>
                    </th></tr>
                    {items.map((item) => {
                      const caseId = item.active_job?.investigation_id ?? item.latest_investigation_id;
                      const progress = item.active_job?.state ?? item.latest_state;
                      return <tr key={item.id}>
                        <td><code className="path">{visibleText(item.path)}</code><br />
                          <span className="muted">Lines {lineRange(item.start_line, item.end_line)}</span></td>
                        <td><code>{visibleText(item.rule_id)}</code></td>
                        <td>{visibleText(item.severity)}</td>
                        <td>{progress ? <Badge state={progress} /> : 'Uninvestigated'}</td>
                        <td><div className="actions">
                          {caseId && <Link className="button secondary" href={caseHref(caseId)} prefetch={false}
                            aria-label={'Open investigation for ' + visibleText(item.path)}>Open investigation</Link>}
                          {(!caseId || progress === 'failed') && <button className="button secondary"
                            type="button" disabled={isBusy}
                            aria-label={(caseId ? 'Retry investigation for ' : 'Start investigation for ') + visibleText(item.path)}
                            onClick={() => { void queue('investigate', (signal) => api.investigate(item.id, signal)); }}>
                            {caseId ? 'Retry investigation' : 'Start investigation'}
                          </button>}
                        </div></td>
                      </tr>;
                    })}
                  </tbody>
                ))}
              </table>
            </div>}
          <Pagination name="Findings pagination" page={findingPages.page} previous={findingPages.previous}
            next={findings.data.next_cursor ? () => findingPages.move(findings.data!.next_cursor!) : undefined} />
          {!loaded.some((item) => item.active_job || item.latest_investigation_id) && !findingCursor && loaded.length > 0
            && <p className="help">No investigations on this page. Start one from a scanner alert.</p>}
        </>}
      </Panel>

      <Panel id="project-jobs" title="Project jobs">
        <button className="button secondary" type="button" onClick={refreshJobs}>
          <RefreshCw size={15} aria-hidden="true" />Refresh jobs
        </button>
        {jobs.error !== undefined && <Failure error={jobs.error} retry={refreshJobs} />}
        {jobs.loading && !jobs.data && <Loading>Loading jobs…</Loading>}
        {jobs.data && <>
          {jobs.data.items.length ? <ul className="job-list">
            {jobs.data.items.map((item) => <li key={item.id} className="job-row">
              <JobSummary job={item} />
              {item.investigation_id ? <Link className="button secondary" href={caseHref(item.investigation_id)} prefetch={false}>
                Open investigation</Link> : <Link className="button secondary" href={projectHref(project, item.id)} prefetch={false}
                  aria-label={'Track job for ' + item.kind + ' ' + shortId(item.id)}>Track job</Link>}
            </li>)}
          </ul> : <p>No jobs on this page.</p>}
          <Pagination name="Jobs pagination" page={jobPages.page} previous={jobPages.previous}
            next={jobs.data.next_cursor ? () => jobPages.move(jobs.data!.next_cursor!) : undefined} />
        </>}
      </Panel>
    </>
  );
}

function TrackedJob({ id, project, onTerminal }: { id: string; project: string; onTerminal: () => void }) {
  const load = useCallback((signal: AbortSignal) => api.job(id, signal), [id]);
  const job = useResource(load, watchJob, id);
  const current = job.data?.project === project ? job.data : undefined;
  const currentState = current?.state;
  useEffect(() => {
    if (currentState === 'done') onTerminal();
  }, [currentState, onTerminal]);
  return <>
    {job.loading && !job.data && <Loading>Looking up the tracked job…</Loading>}
    {job.error !== undefined && <Failure error={job.error} retry={job.refresh} />}
    {current && <div className="job-row" role="status" aria-label="Tracked job">
      <JobSummary job={current} />
      {current.investigation_id && <Link className="button secondary" href={caseHref(current.investigation_id)} prefetch={false}>
        Open investigation</Link>}
    </div>}
  </>;
}
