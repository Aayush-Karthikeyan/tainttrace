import { render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { SystemStatus } from '@/components/system-status';
import { api } from '@/lib/api';

async function loopback(runtime?: string) {
  vi.resetModules();
  vi.stubEnv('TAINTTRACE_RUNTIME', runtime);
  return import('@/lib/loopback');
}

afterEach(() => {
  vi.unstubAllEnvs();
  vi.restoreAllMocks();
});

describe('native and container settings', () => {
  it('uses one fixed API address for each runtime and the same browser address', async () => {
    expect(await loopback()).toMatchObject({ apiOrigin: 'http://127.0.0.1:8000', scriptedDemonstration: false });
    expect(await loopback('container')).toMatchObject({
      apiOrigin: 'http://api:8000', scriptedDemonstration: true, frontendOrigin: 'http://127.0.0.1:3000',
    });
  });

  it.each(['', 'Container', 'http://example.invalid'])('refuses the runtime %j', async (value) => {
    await expect(loopback(value)).rejects.toThrow('must be native or container');
  });

  it('names the scripted demonstration in the system status', async () => {
    vi.spyOn(api, 'health').mockResolvedValue({
      database: 'ok', model: 'ready', model_name: 'scripted-demonstration', model_digest: null, scripted: true,
      worker: 'connected', free_memory_gb: null, jobs: [],
    });
    render(<SystemStatus />);
    expect(await screen.findByRole('heading', { name: 'Scripted demonstration' })).toBeVisible();
    expect(screen.getByText('Not measured in containers')).toBeVisible();
    expect(screen.queryByText('Ollama and model')).not.toBeInTheDocument();
  });
});
