import { type APIRequestContext, expect } from '@playwright/test';

export async function waitForRunComplete(request: APIRequestContext, runId: string, timeout = 30_000) {
  const start = Date.now();
  while (Date.now() - start < timeout) {
    const resp = await request.get(`/api/runs/${runId}`);
    if (!resp.ok()) throw new Error(`GET /api/runs/${runId} failed: ${resp.status()}`);
    const run = await resp.json();
    if (['completed', 'failed', 'cancelled'].includes(run.status)) return run;
    await new Promise(r => setTimeout(r, 1000));
  }
  throw new Error(`Run ${runId} did not complete within ${timeout}ms`);
}
