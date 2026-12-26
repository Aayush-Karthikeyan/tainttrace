import type { NextRequest } from 'next/server';
import { apiOrigin, frontendHost, frontendOrigin, maxImportBytes, writeHeader } from '@/lib/loopback';

type RouteContext = { params: Promise<{ path: string[] }> };

const getRoutes = /^(?:projects|health|findings|projects\/[\w-]+\/jobs|(?:investigations|jobs)\/[\w-]+)$/;
const postRoutes = /^(?:session|projects\/[\w-]+\/(?:scans|imports)|findings\/[\w-]+\/investigations|investigations\/[\w-]+\/reviews)$/;
const noStore = {
  'Cache-Control': 'private, no-store',
  'Content-Security-Policy': "default-src 'none'; frame-ancestors 'none'",
};

function error(status: number, code: string, message: string) {
  return Response.json({ error: { code, message } }, { status, headers: noStore });
}

async function boundedBody(request: Request, limit: number): Promise<ArrayBuffer | undefined> {
  if (!request.body) return undefined;
  if (Number(request.headers.get('content-length')) > limit) throw new RangeError();
  const reader = request.body.getReader();
  const parts: Uint8Array[] = [];
  let size = 0;
  try {
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      size += value.length;
      if (size > limit) {
        void reader.cancel().catch(() => {});
        throw new RangeError();
      }
      parts.push(value);
    }
  } finally {
    reader.releaseLock();
  }

  const body = new Uint8Array(size);
  let offset = 0;
  for (const part of parts) {
    body.set(part, offset);
    offset += part.length;
  }
  return body.buffer;
}

async function forward(request: NextRequest, { params }: RouteContext) {
  const origin = request.headers.get('origin');
  if (
    request.headers.get('host') !== frontendHost ||
    (origin !== null && origin !== frontendOrigin) ||
    request.headers.get('sec-fetch-site') === 'cross-site'
  ) {
    return error(403, 'origin_not_allowed', 'This address or website may not use the local API.');
  }

  const [version, ...segments] = (await params).path;
  const path = segments.join('/');
  const post = request.method === 'POST';
  if (version !== 'v1' || segments.some((segment) => !/^[\w-]{1,100}$/.test(segment))
    || !(post ? postRoutes : getRoutes).test(path)) {
    return error(404, 'not_found', 'This API route does not exist.');
  }

  const headers = new Headers({ Accept: 'application/json' });
  for (const name of ['origin', 'content-type', writeHeader]) {
    const value = request.headers.get(name);
    if (value !== null) headers.set(name, value);
  }
  const session = request.cookies.get('tainttrace_session')?.value;
  if (session && /^[\w-]{1,100}$/.test(session)) {
    headers.set('cookie', 'tainttrace_session=' + session);
  }

  let body: ArrayBuffer | undefined;
  try {
    if (post) body = await boundedBody(request, path.endsWith('/imports') ? maxImportBytes : 32 * 1024);
  } catch (cause) {
    if (cause instanceof RangeError) {
      return error(413, 'request_too_large', path.endsWith('/imports')
        ? 'The report is larger than 2 MiB.'
        : 'The request is too large.');
    }
    return error(400, 'invalid_body', 'The request could not be read.');
  }

  const url = new URL('/api/v1/' + path, apiOrigin);
  url.search = request.nextUrl.search;
  try {
    const upstream = await fetch(url, {
      method: request.method,
      headers,
      body,
      cache: 'no-store',
      redirect: 'manual',
      signal: AbortSignal.any([request.signal, AbortSignal.timeout(15000)]),
    });
    const contentType = upstream.headers.get('content-type');
    if (!contentType?.startsWith('application/json') || upstream.status < 200 || upstream.status >= 600) {
      await upstream.body?.cancel();
      return error(502, 'invalid_upstream', 'The local API returned an unexpected response.');
    }
    const responseHeaders = new Headers({ ...noStore, 'content-type': contentType });
    for (const cookie of upstream.headers.getSetCookie()) responseHeaders.append('set-cookie', cookie);
    return new Response(upstream.body, { status: upstream.status, headers: responseHeaders });
  } catch {
    return error(503, 'api_unavailable', 'The local API is unavailable. Check that FastAPI is running.');
  }
}

export const GET = forward;
export const POST = forward;
