import { randomBytes } from 'node:crypto';
import { type NextRequest, NextResponse } from 'next/server';
import { frontendHost } from '@/lib/loopback';

export function proxy(request: NextRequest) {
  if (request.headers.get('host') !== frontendHost) {
    return new NextResponse('This address is not served.', { status: 403 });
  }

  const development = process.env.NODE_ENV === 'development';
  const nonce = randomBytes(16).toString('base64');
  const nonceSource = "'nonce-" + nonce + "'";
  const policy = [
    "default-src 'none'",
    "script-src 'self' " + nonceSource + " 'strict-dynamic'" + (development ? " 'unsafe-eval'" : ''),
    "style-src 'self' " + (development ? "'unsafe-inline'" : nonceSource),
    "img-src 'self' data:",
    "font-src 'self'",
    "connect-src 'self'" + (development ? ' ws://127.0.0.1:3000' : ''),
    "base-uri 'none'",
    "frame-ancestors 'none'",
    "form-action 'self'",
    "object-src 'none'",
  ].join('; ');

  const headers = new Headers(request.headers);
  headers.set('content-security-policy', policy);
  const response = NextResponse.next({ request: { headers } });
  response.headers.set('Content-Security-Policy', policy);
  response.headers.set('Cache-Control', 'private, no-store');
  return response;
}

export const config = {
  matcher: ['/((?!api/|_next/static/|_next/image/|favicon.ico).*)'],
};
