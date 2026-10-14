import { test as base, expect, request as pwRequest } from '@playwright/test';
import { readFileSync } from 'node:fs';
import { DashboardPage, RunsPage, TemplatesPage, ApprovalsPage, BuilderPage } from '../pages';
import { RunsApi, WorkflowsApi, ApprovalsApi } from '../api';

type Fixtures = {
  dashboardPage: DashboardPage;
  runsPage: RunsPage;
  templatesPage: TemplatesPage;
  approvalsPage: ApprovalsPage;
  builderPage: BuilderPage;
  runsApi: RunsApi;
  workflowsApi: WorkflowsApi;
  approvalsApi: ApprovalsApi;
  authedRequest: Awaited<ReturnType<typeof pwRequest.newContext>>;
};

function getTokenFromState(statePath: string): string | undefined {
  try {
    const state = JSON.parse(readFileSync(statePath, 'utf-8'));
    const ls = state.origins?.[0]?.localStorage ?? [];
    return ls.find((x: any) => x.name === 'agentops.token')?.value;
  } catch { return undefined; }
}

export const test = base.extend<Fixtures>({
  dashboardPage: async ({ page }, use) => { await use(new DashboardPage(page)); },
  runsPage: async ({ page }, use) => { await use(new RunsPage(page)); },
  templatesPage: async ({ page }, use) => { await use(new TemplatesPage(page)); },
  approvalsPage: async ({ page }, use) => { await use(new ApprovalsPage(page)); },
  builderPage: async ({ page }, use) => { await use(new BuilderPage(page)); },
  runsApi: async ({ authedRequest }, use) => { await use(new RunsApi(authedRequest)); },
  workflowsApi: async ({ authedRequest }, use) => { await use(new WorkflowsApi(authedRequest)); },
  approvalsApi: async ({ authedRequest }, use) => { await use(new ApprovalsApi(authedRequest)); },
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
});

export { expect };
