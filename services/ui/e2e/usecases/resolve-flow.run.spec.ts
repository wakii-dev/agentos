/**
 * intake-resolvable-inputs (option B — resolve-before-propose) — full UI E2E on the REAL
 * đối-soát session (ts_c2fb248f8803), through the browser + ingress + auth.
 *
 *   A. Resume → "Dựng đội": the build does NOT dead-end (old code refused here) AND — option B
 *      — it does NOT advance to a placeholder-wired draft team. It STAYS in Cổng vào and
 *      surfaces the "Cần bạn xác nhận" (UnresolvedPanel) with the gaps.
 *   B. Resolve the 4 source_choice (dropdown → from_ref) + the union op_param (shared
 *      OpChainEditorCore → union_columns + as). "Áp dụng" is DISABLED until every gap filled.
 *   C. Apply → rebuild → the panel clears (unresolved → 0) AND the wizard NOW advances to the
 *      proposed team (phase-2) — resolve-before-propose.
 *
 * Self-authenticates (fresh /api/auth/login token seeded into localStorage).
 */
import { test, expect, request as pwRequest } from '@playwright/test';

const BASE = process.env.E2E_BASE_URL || 'https://agentops.test';
const SESSION = 'ts_c2fb248f8803';
const SHOT = '/tmp/e2e-artifacts';

test('option B: build stays → resolve panel → converge + advance (real đối-soát session)', async ({ page }) => {
  test.setTimeout(180_000);

  // 1) fresh login + seed localStorage bearer
  const ctx = await pwRequest.newContext({ baseURL: BASE, ignoreHTTPSErrors: true });
  const login = await ctx.post('/api/auth/login', { data: { username: 'finance.lead', password: 'demo' } });
  expect(login.ok(), `login failed: ${login.status()}`).toBeTruthy();
  const body = await login.json();
  await ctx.dispose();
  await page.goto('/');
  await page.evaluate(([t, u]) => {
    localStorage.setItem('agentops.token', t as string);
    localStorage.setItem('agentops.user', u as string);
  }, [body.access_token as string, JSON.stringify(body.user ?? {})]);

  // 2) resume + build
  await page.goto(`/teams/new?session=${SESSION}`);
  const closeAssistant = page.getByRole('button', { name: /Đóng trợ lý/i });
  if (await closeAssistant.isVisible({ timeout: 5_000 }).catch(() => false)) {
    await closeAssistant.click().catch(() => {});
  }
  const buildBtn = page.getByTestId('intake-build');
  await expect(buildBtn).toBeVisible({ timeout: 60_000 });
  await expect(buildBtn).toBeEnabled({ timeout: 60_000 });
  await buildBtn.click();

  // 3) option B: the build STAYS in Cổng vào and surfaces the panel HERE (no advance to a
  //    placeholder-wired draft team). Proves both "no dead-end" AND "resolve-before-propose".
  const panel = page.getByTestId('unresolved-panel');
  await expect(panel).toBeVisible({ timeout: 90_000 });
  await expect(page.getByTestId('phase-2-agents')).toBeHidden(); // did NOT advance yet
  await page.screenshot({ path: `${SHOT}/01-degrade-panel-stay.png`, fullPage: true }).catch(() => {});
  const apply = page.getByTestId('unresolved-apply');
  await expect(apply).toBeDisabled(); // batch gate

  // 4) resolve the 4 source_choice gaps
  await page.getByTestId('unresolved-source-select-0').selectOption('BC_113_BRAVO');
  for (const i of [1, 2, 3]) {
    await page.getByTestId(`unresolved-source-select-${i}`).selectOption('Report FRT');
  }

  // 5) resolve the union op_param (transform_index 4 → editor op index 0)
  const unionEditor = page.getByTestId('unresolved-union-editor-4');
  await expect(unionEditor).toBeVisible();
  const col0 = unionEditor.locator('[data-testid="op-union-col-0-0"] input, input[data-testid="op-union-col-0-0"]').first();
  const col1 = unionEditor.locator('[data-testid="op-union-col-0-1"] input, input[data-testid="op-union-col-0-1"]').first();
  await col0.fill('PaymentRequestCode');
  await col0.press('Enter').catch(() => {});
  await col1.fill('Mã đối soát');
  await col1.press('Enter').catch(() => {});
  await unionEditor.getByTestId('op-union-as-0').fill('Ma_Doi_soat');

  // 6) apply → single batch rebuild
  await expect(apply).toBeEnabled({ timeout: 15_000 });
  await page.screenshot({ path: `${SHOT}/02-resolved-ready.png`, fullPage: true }).catch(() => {});
  await apply.click();

  // 7) option-B convergence: the panel disappears (unresolved → 0) AND the wizard now advances
  //    to the proposed team (resolve-before-propose).
  await expect(panel).toBeHidden({ timeout: 90_000 });
  await expect(page.getByTestId('phase-2-agents')).toBeVisible({ timeout: 90_000 });
  await page.screenshot({ path: `${SHOT}/03-converged-advanced.png`, fullPage: true }).catch(() => {});
});
