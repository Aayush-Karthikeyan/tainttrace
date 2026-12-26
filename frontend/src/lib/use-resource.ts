'use client';

import { useEffect, useReducer, useState } from 'react';
import { ApiError } from './api';

export function useResource<T>(
  read: (signal: AbortSignal) => Promise<T>,
  active?: (value: T) => boolean,
  key?: unknown,
) {
  const [state, setState] = useState<{ data?: T; error?: unknown; revision?: number; key?: unknown }>({});
  const [revision, refresh] = useReducer((n: number) => n + 1, 0);
  useEffect(() => {
    const abort = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    let failures = 0;

    async function tick() {
      let next: boolean;
      try {
        const data = await read(abort.signal);
        if (abort.signal.aborted) return;
        setState({ data, revision, key });
        failures = 0;
        next = active?.(data) ?? false;
      } catch (error) {
        if (abort.signal.aborted) return;
        setState((previous) => ({ data: previous.key === key ? previous.data : undefined, error, key, revision }));
        failures += 1;
        next = !(error instanceof ApiError) || error.status === 0 || error.status >= 500;
      }
      if (next) timer = setTimeout(tick, Math.min(3000 * 2 ** Math.max(failures - 1, 0), 30000));
    }

    void tick();
    return () => {
      abort.abort();
      clearTimeout(timer);
    };
  }, [read, active, revision, key]);

  return {
    data: state.key === key ? state.data : undefined,
    error: state.key === key ? state.error : undefined,
    loading: state.key !== key || state.revision !== revision,
    refresh,
  };
}
