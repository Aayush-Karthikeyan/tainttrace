import type { components, operations } from './api-schema';
import { writeHeader } from './loopback';

export type Schema = components['schemas'];
type Operation = keyof operations;

export class ApiError extends Error {
  constructor(readonly status: number, readonly code: string, message: string) {
    super(message);
    this.name = 'ApiError';
  }
}

type Success<K extends Operation> = operations[K]['responses'][
  Extract<200 | 202, keyof operations[K]['responses']>
];
type ResponseBody<K extends Operation> = Success<K> extends
  { content: { 'application/json': infer Body } } ? Body : never;

async function request<K extends Operation>(
  operation: K, path: string, options: { signal?: AbortSignal; body?: unknown; file?: File } = {},
): Promise<ResponseBody<K>> {
  const write = ['start_session', 'queue_scan', 'queue_import', 'queue_investigation', 'submit_review']
    .some((name) => name === operation);
  const headers = new Headers({ Accept: 'application/json' });
  const payload = options.file ?? (options.body === undefined ? undefined : JSON.stringify(options.body));
  if (write) headers.set(writeHeader, '1');
  if (payload !== undefined) headers.set('Content-Type', 'application/json');

  let response: Response;
  try {
    response = await fetch('/api/v1' + path, {
      method: write ? 'POST' : 'GET',
      body: payload, headers, credentials: 'same-origin', cache: 'no-store', signal: options.signal,
    });
  } catch (cause) {
    if (options.signal?.aborted) throw cause;
    throw new ApiError(0, 'connection_lost', 'The connection was interrupted. Check that the local app is running.');
  }
  const data: unknown = await response.json().catch(() => undefined);
  if (!response.ok) {
    const error = typeof data === 'object' && data !== null && 'error' in data ? data.error : null;
    if (response.status === 401 && operation !== 'start_session') {
      window.dispatchEvent(new Event('tainttrace-session-expired'));
    }
    if (error && typeof error === 'object' && 'message' in error && typeof error.message === 'string'
      && 'code' in error && typeof error.code === 'string') {
      throw new ApiError(response.status, error.code, error.message);
    }
    throw new ApiError(response.status, 'request_failed', 'The local request failed. Please try again.');
  }
  if (data === undefined) throw new ApiError(502, 'invalid_response', 'The local API returned an unreadable response.');
  return data as ResponseBody<K>;
}

function pageQuery(cursor: string | null, project?: string) {
  const query = new URLSearchParams({ limit: '15' });
  if (cursor) query.set('cursor', cursor);
  if (project) query.set('project', project);
  return '?' + query.toString();
}

const segment = encodeURIComponent;

export const api = {
  session: (body: Schema['SessionIn']) => request('start_session', '/session', { body }),
  projects: (signal?: AbortSignal) => request('list_projects', '/projects', { signal }),
  findings: (project: string, cursor: string | null, signal?: AbortSignal) =>
    request('list_findings', '/findings' + pageQuery(cursor, project), { signal }),
  jobs: (project: string, cursor: string | null, signal?: AbortSignal) =>
    request('list_jobs', '/projects/' + segment(project) + '/jobs' + pageQuery(cursor), { signal }),
  job: (id: string, signal?: AbortSignal) => request('read_job', '/jobs/' + segment(id), { signal }),
  scan: (project: string, signal?: AbortSignal) =>
    request('queue_scan', '/projects/' + segment(project) + '/scans', { signal }),
  import: (project: string, file: File, signal?: AbortSignal) =>
    request('queue_import', '/projects/' + segment(project) + '/imports', { file, signal }),
  investigate: (id: string, signal?: AbortSignal) =>
    request('queue_investigation', '/findings/' + segment(id) + '/investigations', { signal }),
  investigation: (id: string, signal?: AbortSignal) =>
    request('read_investigation', '/investigations/' + segment(id), { signal }),
  review: (id: string, body: Schema['ReviewIn'], signal?: AbortSignal) =>
    request('submit_review', '/investigations/' + segment(id) + '/reviews', { body, signal }),
  health: (signal?: AbortSignal) => request('health', '/health', { signal }),
};

export function message(cause: unknown) {
  return cause instanceof ApiError ? cause.message : 'The local request could not be completed.';
}
