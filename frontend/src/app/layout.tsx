import type { Metadata } from 'next';
import { connection } from 'next/server';
import { Shell } from '@/components/shell';
import { scriptedDemonstration } from '@/lib/loopback';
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
        {scriptedDemonstration && <p className="demonstration" role="note">
          <strong>Scripted demonstration.</strong> No AI model runs here. A fixed rule writes every recommendation.
        </p>}
        <Shell demonstration={scriptedDemonstration}>{children}</Shell>
      </body>
    </html>
  );
}
