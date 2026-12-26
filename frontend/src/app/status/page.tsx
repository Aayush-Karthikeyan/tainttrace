import type { Metadata } from 'next';
import { SystemStatus } from '@/components/system-status';

export const metadata: Metadata = { title: 'System status' };

export default function StatusPage() {
  return <SystemStatus />;
}
