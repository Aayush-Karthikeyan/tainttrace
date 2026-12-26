import { act, renderHook } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { useResource } from '@/lib/use-resource';
import { activeJob } from '@/lib/presentation';

afterEach(() => vi.useRealTimers());

it('polls active jobs and stops on a terminal state, with no overlapping requests', async () => {
  vi.useFakeTimers();
  let finish!: (state: string) => void;
  const read = vi.fn<(signal: AbortSignal) => Promise<string>>()
    .mockImplementationOnce(() => new Promise((resolve) => { finish = resolve; }))
    .mockResolvedValueOnce('done');
  const { result } = renderHook(() => useResource(read, activeJob));
  await act(async () => vi.advanceTimersByTimeAsync(9000));
  expect(read).toHaveBeenCalledTimes(1);
  await act(async () => { finish('running'); });
  expect(result.current.data).toBe('running');
  await act(async () => vi.advanceTimersByTimeAsync(3000));
  expect(result.current.data).toBe('done');
  await act(async () => vi.advanceTimersByTimeAsync(12000));
  expect(read).toHaveBeenCalledTimes(2);
});

it('aborts an in-flight request when leaving the page', () => {
  const read = vi.fn<(signal: AbortSignal) => Promise<string>>(() => new Promise(() => {}));
  const { unmount } = renderHook(() => useResource(read, activeJob));
  const [signal] = read.mock.calls[0];
  unmount();
  expect(signal.aborted).toBe(true);
});
