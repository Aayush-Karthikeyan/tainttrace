import type { Schema } from './api';

type Review = Schema['ReviewIn'];
export type ReviewReceipt = { requestId: string; revision: number; fingerprint: string };

const key = (id: string) => 'tainttrace:pending-review:' + id;

export function readReceipt(id: string): ReviewReceipt | undefined {
  try {
    const raw = sessionStorage.getItem(key(id));
    if (!raw) return;
    const parsed = JSON.parse(raw) as Partial<ReviewReceipt> | null;
    if (parsed && typeof parsed.requestId === 'string' && /^[a-zA-Z0-9_-]{1,80}$/.test(parsed.requestId)
      && typeof parsed.revision === 'number' && Number.isInteger(parsed.revision)
      && parsed.revision >= 0 && parsed.revision <= 32
      && typeof parsed.fingerprint === 'string' && /^[a-f0-9]{64}$/.test(parsed.fingerprint)) {
      return { requestId: parsed.requestId, revision: parsed.revision, fingerprint: parsed.fingerprint };
    }
  } catch {
    // Storage may be disabled. The open workspace still keeps a retry in memory.
  }
}

export function saveReceipt(id: string, receipt?: ReviewReceipt) {
  try {
    if (receipt) sessionStorage.setItem(key(id), JSON.stringify(receipt));
    else sessionStorage.removeItem(key(id));
  } catch {
    // The review request remains usable when browser storage is unavailable.
  }
}

export async function fingerprint(review: Review): Promise<string> {
  const fields = [review.request_id, review.revision, review.action, review.rationale, review.reviewer ?? null];
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(JSON.stringify(fields)));
  return Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, '0')).join('');
}
