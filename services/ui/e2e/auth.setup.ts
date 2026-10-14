import { test as setup, expect, request } from '@playwright/test';
import { writeFileSync, mkdirSync } from 'node:fs';
import { dirname } from 'node:path';

/**
 * F1 auth setup — logs in via the real API and persists credentials as
 * Playwright storageState. The app reads its bearer from
 * `localStorage['agentops.token']` (see services/ui/src/lib/api.js), so we seed
 * localStorage rather than cookies. The `audit` project reuses this state so
 * every protected page boots authenticated.
 */
const BASE_URL = process.env.E2E_BASE_URL || 'http://agentops.test';
const USERNAME = process.env.E2E_USER || 'finance.lead';
const PASSWORD = process.env.E2E_PASS || 'demo';
const STATE_PATH = 'e2e/.auth/state.json';

setup('authenticate', async () => {
  const ctx = await request.newContext({ baseURL: BASE_URL, ignoreHTTPSErrors: true });
  const res = await ctx.post('/api/auth/login', {
    data: { username: USERNAME, password: PASSWORD },
  });
  expect(res.ok(), `login failed: ${res.status()} ${await res.text()}`).toBeTruthy();

  const body = await res.json();
  const accessToken = body.access_token as string | undefined;
  expect(accessToken, 'login response had no access_token').toBeTruthy();

  const state = {
    cookies: [],
    origins: [
      {
        origin: BASE_URL,
        localStorage: [
          { name: 'agentops.token', value: accessToken as string },
          { name: 'agentops.user', value: JSON.stringify(body.user ?? {}) },
        ],
      },
    ],
  };

  mkdirSync(dirname(STATE_PATH), { recursive: true });
  writeFileSync(STATE_PATH, JSON.stringify(state, null, 2));
  await ctx.dispose();
});
