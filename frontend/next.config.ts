import type { NextConfig } from 'next';

const config: NextConfig = {
  poweredByHeader: false,
  distDir: process.env.TAINTTRACE_BROWSER_TEST === 'isolated' ? '.next-e2e' : '.next',
  // Only the image build needs the standalone server. The native workflow uses next start.
  output: process.env.TAINTTRACE_IMAGE_BUILD === '1' ? 'standalone' : undefined,
  devIndicators: false,
  experimental: { cpus: 2 },
  async headers() {
    return [{
      source: '/:path*',
      headers: [
        { key: 'X-Content-Type-Options', value: 'nosniff' },
        { key: 'X-Frame-Options', value: 'DENY' },
        { key: 'Referrer-Policy', value: 'no-referrer' },
        { key: 'Permissions-Policy', value: 'camera=(), microphone=(), geolocation=()' },
        { key: 'Cross-Origin-Resource-Policy', value: 'same-origin' },
      ],
    }];
  },
};

export default config;
