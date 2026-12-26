import type { Metadata } from 'next';
import { connection } from 'next/server';
import { Shell } from '@/components/shell';
import './globals.css';

export const metadata: Metadata = {
  title: { default: 'TaintTrace', template: '%s · TaintTrace' },
  description: 'Local workspace for reviewing Java SQL injection scanner alerts.',
  robots: { index: false, follow: false },
};

export default async function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  await connection();
  return (
    <html lang="en">
      <body>
        <a className="skip-link" href="#main">Skip to main content</a>
        <Shell>{children}</Shell>
      </body>
    </html>
  );
}
