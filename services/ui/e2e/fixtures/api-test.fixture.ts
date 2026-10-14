import { test as base, expect } from '@playwright/test';
import { readFileSync } from 'node:fs';

/**
 * Extended test for contract specs that need authenticated API requests.
 * Reads Bearer token from storageState and injects into request context.
 */
function getToken(statePath: string): string | undefined {
  try {
    const state = JSON.parse(readFileSync(statePath, 'utf-8'));
    return state.origins?.[0]?.localStorage?.find((x: any) => x.name === 'agentops.token')?.value;
  } catch { return undefined; }
}

type ContractFixtures = {
  authedRequest: ReturnType<typeof base['request']> extends infer R ? R : never;
};

export const test = base.extend<{ apiContext: Awaited<ReturnType<typeof base.request>> }>({
  apiContext: async ({ playwright }, use) => {
    const token = getToken('e2e/.auth/finance.lead.json');
    const ctx = await playwright.request.newContext({
      baseURL: process.env.E2E_BASE_URL || 'https://agentops.test',
      ignoreHTTPSErrors: true,
      extraHTTPHeaders: token ? { Authorization: `Bearer ${token}` } : {},
    });
    await use(ctx);
    await ctx.dispose();
  },
});

export { expect };

/** Create an API context for a specific role */
export async function createRoleContext(playwright: any, role: string) {
  const token = getToken(`e2e/.auth/${role}.json`);
  return playwright.request.newContext({
    baseURL: process.env.E2E_BASE_URL || 'https://agentops.test',
    ignoreHTTPSErrors: true,
    extraHTTPHeaders: token ? { Authorization: `Bearer ${token}` } : {},
  });
}
