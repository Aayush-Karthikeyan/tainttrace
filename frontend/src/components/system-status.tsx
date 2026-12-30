'use client';

import { RefreshCw } from 'lucide-react';
import { api, type Schema } from '@/lib/api';
import { activeJob, label, reason } from '@/lib/presentation';
import { useResource } from '@/lib/use-resource';
import { Failure, Heading, Loading, Panel } from './ui';

const watchHealth = (status: Schema['HealthOut']) => status.database !== 'ok' || status.model === 'checking'
  || status.jobs.some((job) => job.count > 0 && activeJob(job.state));
const queueStates = ['queued', 'running', 'waiting', 'done', 'failed'];

export function SystemStatus() {
  const health = useResource(api.health, watchHealth);
  const info = health.data;
  return <>
    <Heading section="Local services" title="System status">
      Check the private database, background worker, and local model before investigating.
    </Heading>
    <button className="button secondary" type="button" onClick={health.refresh} disabled={health.loading}>
      <RefreshCw size={15} aria-hidden="true" />Refresh status
    </button>
    {health.error !== undefined && <Failure error={health.error} retry={health.refresh} />}
    {health.loading && !info && <Loading>Checking local services…</Loading>}
    <Panel id="services" title="Services">
      <dl className="metrics">
        <div><dt>FastAPI</dt><dd>{health.error ? 'Unavailable' : info ? 'Connected' : 'Checking'}</dd></div>
        <div><dt>Private PostgreSQL</dt><dd>{health.error || !info ? 'Status unavailable'
          : info.database === 'ok' ? 'Available' : info.database === 'out_of_date' ? 'Migration required' : 'Unavailable'}</dd></div>
        <div><dt>Background worker</dt><dd>{health.error || !info || info.worker === 'unknown' ? 'Status unavailable'
          : info.worker === 'connected' ? 'Connected to PostgreSQL' : 'No worker connected'}</dd></div>
        <div><dt>Available memory</dt><dd>{health.error || info?.free_memory_gb == null ? (info?.scripted ? 'Not measured in containers' : 'Status unavailable')
          : info.free_memory_gb.toLocaleString() + ' GiB'}</dd></div>
      </dl>
    </Panel>
    {info && !health.error && <>
      <Panel id="model" title={info.scripted ? 'Scripted demonstration' : 'Ollama and model'}>
        {info.scripted && <p>No AI model runs here. A fixed rule answers every investigation. Ollama is not connected.</p>}
        <dl className="keyvals">
          <div><dt>{info.scripted ? 'Answer source' : 'Configured model'}</dt><dd><code>{info.model_name}</code></dd></div>
          <div><dt>Readiness</dt><dd>{info.scripted && info.model === 'ready' ? 'Demonstration ready' : info.scripted && info.model === 'checking' ? 'Checking'
            : ['checking', 'ready'].includes(info.model) ? label(info.model) : reason(info.model)}</dd></div>
          {info.model_digest && <div className="col-span-full"><dt>Installed model digest</dt><dd><code>{info.model_digest}</code></dd></div>}
        </dl>
      </Panel>
      <Panel id="queue" title="Job queue">
        {info.database === 'ok' ? <dl className="metrics">
          {queueStates.map((state) => <div key={state}><dt>{label(state)}</dt>
            <dd>{info.jobs.find((row) => row.state === state)?.count ?? 0}</dd></div>)}
        </dl> : <p>Job counts are unavailable until the private database is ready.</p>}
        {info.worker === 'not_connected' && <p>Queued jobs need a running worker. Start it to resume the queue.</p>}
        <p>Jobs can wait when the model is busy, unavailable, or needs more memory. The worker retries when its waiting period ends.</p>
      </Panel>
    </>}
  </>;
}
