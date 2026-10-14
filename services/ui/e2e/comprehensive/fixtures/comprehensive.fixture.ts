import { test as base, expect, request as pwRequest } from '@playwright/test';
import { readFileSync } from 'node:fs';
import { uniquePrefix, seedTestWorkflow, seedTestRun, cleanup } from './seed';

function getTokenFromState(statePath: string): string | undefined {
  try {
    const state = JSON.parse(readFileSync(statePath, 'utf-8'));
    const ls = state.origins?.[0]?.localStorage ?? [];
    return ls.find((x: any) => x.name === 'agentops.token')?.value;
  } catch { return undefined; }
}

type SeedFixture = {
  workflow(opts?: { namePrefix?: string; domain?: string; definition?: any }): Promise<{ id: string; name: string }>;
  run(workflowId: string, opts?: { input?: any }): Promise<{ id: string }>;
  trackedIds: { workflows: string[]; runs: string[]; approvals: string[] };
};

type ComprehensiveFixtures = {
  seed: SeedFixture;
  authedRequest: Awaited<ReturnType<typeof pwRequest.newContext>>;
};

export const test = base.extend<ComprehensiveFixtures>({
  authedRequest: async ({ playwright }, use) => {
    const token = getTokenFromState('e2e/.auth/finance.lead.json');
    const ctx = await playwright.request.newContext({
      baseURL: process.env.E2E_BASE_URL || 'https://agentops.test',
      ignoreHTTPSErrors: true,
      extraHTTPHeaders: token ? { Authorization: `Bearer ${token}` } : {},
    });
    await use(ctx);
    await ctx.dispose();
  },

  seed: async ({ authedRequest }, use) => {
    const trackedIds: SeedFixture['trackedIds'] = { workflows: [], runs: [], approvals: [] };

    const seedObj: SeedFixture = {
      trackedIds,
      async workflow(opts) {
        const prefix = opts?.namePrefix ?? uniquePrefix();
        const result = await seedTestWorkflow(authedRequest, { ...opts, namePrefix: prefix });
        trackedIds.workflows.push(result.id);
        return result;
      },
      async run(workflowId, opts) {
        const result = await seedTestRun(authedRequest, workflowId, opts);
        trackedIds.runs.push(result.id);
        return result;
      },
    };

    await use(seedObj);

    // Teardown: cleanup all tracked IDs
    await cleanup(authedRequest, trackedIds);
  },
});

export { expect };
