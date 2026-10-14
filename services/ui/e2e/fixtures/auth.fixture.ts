import { test as setup, expect, request } from '@playwright/test';
import { mkdirSync, writeFileSync } from 'node:fs';

const BASE_URL = process.env.E2E_BASE_URL || 'https://agentops.test';
const AUTH_DIR = 'e2e/.auth';
const USERS = ['finance.lead', 'finance.approver', 'finance.auditor', 'admin.platform'] as const;

mkdirSync(AUTH_DIR, { recursive: true });

for (const username of USERS) {
  setup(`authenticate ${username}`, async () => {
    const ctx = await request.newContext({ baseURL: BASE_URL, ignoreHTTPSErrors: true });
    const res = await ctx.post('/api/auth/login', {
      data: { username, password: 'demo' },
    });
    expect(res.ok(), `login failed for ${username}: ${res.status()}`).toBeTruthy();

    const body = await res.json();
    const state = {
      cookies: [],
      origins: [{
        origin: BASE_URL,
        localStorage: [
          { name: 'agentops.token', value: body.access_token },
          { name: 'agentops.user', value: JSON.stringify(body.user ?? {}) },
        ],
      }],
    };

    writeFileSync(`${AUTH_DIR}/${username}.json`, JSON.stringify(state, null, 2));
    await ctx.dispose();
  });
}
