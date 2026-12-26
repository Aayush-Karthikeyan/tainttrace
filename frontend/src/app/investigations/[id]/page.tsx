import type { Metadata } from 'next';
import { Investigation } from '@/components/investigation';

export const metadata: Metadata = { title: 'Investigation' };

export default async function InvestigationPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <Investigation key={id} id={id} />;
}
