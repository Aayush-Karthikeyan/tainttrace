import { Findings } from '@/components/findings';

export default async function Home({ searchParams }: {
  searchParams: Promise<{ project?: string | string[]; job?: string | string[] }>;
}) {
  const params = await searchParams;
  return <Findings project={typeof params.project === 'string' ? params.project : undefined}
    jobId={typeof params.job === 'string' ? params.job : undefined} />;
}
