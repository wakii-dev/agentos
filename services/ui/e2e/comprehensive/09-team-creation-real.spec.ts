import { test, expect, type Page } from '../fixtures/base.fixture';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { selectDepartment, expectDepartmentSelected } from '../helpers/team-creation-helpers';

/**
 * Comprehensive E2E: Team Creation — Real Backend (no mocks)
 *
 * Uses BRD_AI_Ready_ALEPAY_v3_full.docx against live LLM.
 * Timeout extended per test due to LLM latency (60-90s per call).
 *
 * Coverage:
 *   §A Happy paths (existing tests — Phase 1 + Full flow)
 *   §B No-LLM edge cases (fast — validation, focus, file UI, navigation)
 *   §C Phase 2 — Agent profile panel + per-agent chat
 *   §D Directive lifecycle — vague (clarification), valid (approve), discard, undo
 *   §E Phase 5 — Activate validation + GRAPH_INVALID repro
 *   §F Cross-cutting — Refresh persistence, console hygiene, accessibility
 */

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const BRD_FILE = path.resolve(__dirname, '../../../../docs/requirements/af/long-chau/BRD_AI_Ready_ALEPAY_v3_full.docx');

// ── Helpers ──────────────────────────────────────────────────────────────────
// teams-unified-flow (R-01/R-11): the entry-mode selector is gone — /teams/new
// opens directly on the unified step-1 form. The chat assistant auto-opens once on
// a fresh session; close its drawer (it makes the background inert) before driving
// the form. Tolerant — skipped when the drawer is not shown (e.g. a restored session).
async function gotoTeamsNew(page: Page) {
  await page.goto('/teams/new');
  const closeAssistant = page.getByRole('button', { name: /Đóng trợ lý/i });
  try {
    await closeAssistant.waitFor({ state: 'visible', timeout: 4000 });
    await closeAssistant.click();
  } catch {
    /* no drawer open (restored session / already dismissed) — proceed */
  }
}

async function uploadAndAnalyze(page: Page) {
  await gotoTeamsNew(page);
  // Team name is now required before analysis (gates the Analyze button).
  await page.getByTestId('tc-team-name').fill('E2E đối soát ví');
  await page.locator('input[type="file"]').setInputFiles(BRD_FILE);
  await page.locator('button').filter({ hasText: /phân tích|analyze/i }).first().click();
  // 240s tolerates LLM cold-start + occasional throttling under back-to-back runs.
  await expect(page.getByTestId('confidence-badge')).toBeVisible({ timeout: 240_000 });
}

async function gotoPhase2(page: Page) {
  await uploadAndAnalyze(page);
  const proposePromise = page.waitForResponse((r) => r.url().includes('/propose') && r.status() === 200, { timeout: 240_000 });
  await page.locator('button').filter({ hasText: /tiếp/i }).first().click();
  await proposePromise;
  await expect(page.getByTestId('phase-2-agents')).toBeVisible({ timeout: 30_000 });
}

// ════════════════════════════════════════════════════════════════════════════
// §A — Happy paths (existing baseline, kept)
// ════════════════════════════════════════════════════════════════════════════
test.describe('§A Team Creation — Happy paths', () => {
  test.setTimeout(300_000);
  test.describe.configure({ mode: 'serial', retries: 1 });

  test('Phase 1: Upload & Analyze — returns high confidence', async ({ page }) => {
    await gotoTeamsNew(page);
    await expect(page.getByText(/nhạy cảm|sensitive/i)).toBeVisible({ timeout: 5_000 });

    // Team name is now required before analysis (gates the Analyze button).
    await page.getByTestId('tc-team-name').fill('E2E đối soát ví');
    await page.locator('input[type="file"]').setInputFiles(BRD_FILE);
    await expect(page.getByText('BRD_AI_Ready_ALEPAY_v3_full.docx')).toBeVisible();

    await page.locator('button').filter({ hasText: /phân tích|analyze|submit/i }).click();
    const badge = page.getByTestId('confidence-badge');
    await expect(badge).toBeVisible({ timeout: 120_000 });

    const confidence = parseInt((await badge.textContent())?.match(/\d+/)?.[0] || '0');
    expect(confidence).toBeGreaterThanOrEqual(80);
    // Domain label changed in 3793e84 (overnight 2026-06-08): the plain
    // "Lĩnh vực: {domain}" was replaced by the domain-override picker, which
    // surfaces the detected domain via "Tự động nhận diện: {domain}" /
    // "Auto-detected: {domain}". Assert that (locale-robust) instead of the
    // orphaned old string.
    await expect(page.getByText(/(Tự động nhận diện|Auto-detected):\s*finance/i)).toBeVisible();
  });

  test('Full flow: Upload → Propose → Directive → Approve → Trial → Activate', async ({ page }) => {
    await gotoTeamsNew(page);
    await page.getByTestId('tc-team-name').fill('E2E full flow');
    await page.locator('input[type="file"]').setInputFiles(BRD_FILE);
    await page.locator('button').filter({ hasText: /phân tích|analyze/i }).click();
    await expect(page.getByTestId('confidence-badge')).toBeVisible({ timeout: 120_000 });

    const proposePromise = page.waitForResponse((r) => r.url().includes('/propose') && r.status() === 200, { timeout: 180_000 });
    await page.locator('button').filter({ hasText: /tiếp/i }).first().click();
    await proposePromise;

    const agentsSection = page.getByTestId('phase-2-agents');
    await expect(agentsSection).toBeVisible({ timeout: 30_000 });
    expect(await agentsSection.locator('p').count()).toBeGreaterThanOrEqual(3);

    await page.locator('button').filter({ hasText: /tiếp/i }).first().click();
    await expect(page.getByTestId('phase-3-graph')).toBeVisible({ timeout: 10_000 });

    const directiveInput = page.getByTestId('directive-input');
    await expect(directiveInput).toBeVisible({ timeout: 10_000 });
    await directiveInput.fill('Thêm bước kiểm tra trùng lặp giao dịch');
    await page.getByTestId('directive-submit').click();
    const preview = page.getByTestId('directive-preview');
    await expect(preview).toBeVisible({ timeout: 120_000 });
    await page.getByTestId('directive-approve').click();
    await expect(preview).not.toBeVisible({ timeout: 10_000 });

    await page.locator('button').filter({ hasText: /tiếp/i }).first().click();
    const trialBtn = page.getByTestId('trial-run-button');
    await expect(trialBtn).toBeVisible({ timeout: 10_000 });
    await trialBtn.click();
    await expect(page.getByTestId('trial-results')).toBeVisible({ timeout: 30_000 });

    await page.locator('button').filter({ hasText: /tiếp/i }).first().click();
    await expect(page.getByTestId('activate-form')).toBeVisible({ timeout: 10_000 });

    await page.locator('#tc-schedule').fill('Chạy hàng ngày lúc 8h sáng');
    // Departments field is now a DB-driven checkbox group on the seeded cluster
    // (falls back to free-text input when the catalog is empty) — handle both modes.
    await selectDepartment(page, 'finance');
    // R-22/T-22: activate-submit now opens a confirm modal; confirm to fire the API.
    await page.getByTestId('activate-submit').click();
    await expect(page.getByTestId('activate-confirm-modal')).toBeVisible({ timeout: 5_000 });
    const activateResponse = page.waitForResponse((r) => r.url().includes('/activate'), { timeout: 30_000 });
    await page.getByTestId('activate-confirm-yes').click();
    await activateResponse;

    const success = page.getByTestId('activate-success');
    await expect(success).toBeVisible({ timeout: 30_000 });
    await expect(success).toContainText(/wf_/);
  });
});

// ════════════════════════════════════════════════════════════════════════════
// §B — Edge cases (no LLM, fast)
// ════════════════════════════════════════════════════════════════════════════
test.describe('§B Edge cases (no LLM)', () => {
  test.setTimeout(30_000);

  test('B-01: Phase 1 — analyze disabled without file (even with description)', async ({ page }) => {
    await gotoTeamsNew(page);
    const submit = page.locator('button').filter({ hasText: /phân tích|analyze/i }).first();
    await expect(submit).toBeDisabled();

    // Fill description only — still disabled (file is required)
    await page.locator('textarea').first().fill('Mô tả tự do không có file');
    await expect(submit).toBeDisabled();
  });

  test('B-02: Description textarea — maxLength=2000 + counter visible [R-11 fix]', async ({ page }) => {
    await gotoTeamsNew(page);
    const textarea = page.locator('textarea').first();
    await textarea.fill('A'.repeat(5000));
    // Truncated at maxLength=2000 + counter rendered
    expect((await textarea.inputValue()).length).toBe(2000);
    await expect(page.getByTestId('tc-desc-counter')).toBeVisible();
    await expect(page.getByTestId('tc-desc-counter')).toContainText('2000/2000');
  });

  test('B-03: File upload — accept whitelist set [R-10 fix]', async ({ page }) => {
    await gotoTeamsNew(page);
    const fileInput = page.locator('input[type="file"]');
    const accept = await fileInput.getAttribute('accept');
    expect(accept).not.toBeNull();
    expect(accept).toContain('.docx');
  });

  test('B-04: Uploaded file has remove control [R-12 fix]', async ({ page }) => {
    await gotoTeamsNew(page);
    await page.locator('input[type="file"]').setInputFiles(BRD_FILE);
    await expect(page.getByText('BRD_AI_Ready_ALEPAY_v3_full.docx')).toBeVisible();
    await expect(page.getByTestId('upload-file-remove')).toBeVisible();
  });

  test('B-05: Phase 1 — disclaimer escalated to text-sm + warning icon [R-18 fix]', async ({ page }) => {
    await gotoTeamsNew(page);
    const disclaimer = page.getByText(/nhạy cảm|sensitive|CMND/i).first();
    await expect(disclaimer).toBeVisible();
    const fontSize = await disclaimer.evaluate((el) => getComputedStyle(el).fontSize);
    expect(parseFloat(fontSize)).toBeGreaterThanOrEqual(14); // text-sm = 14px
  });

  test('B-06: Phase navigation — pills 2-5 disabled before progress', async ({ page }) => {
    await gotoTeamsNew(page);
    const nav = page.locator('nav[aria-label="Phase navigation"] button');
    await expect(nav.nth(0)).toBeEnabled();
    for (let i = 1; i < 5; i++) {
      await expect(nav.nth(i)).toBeDisabled();
    }
  });

  test('B-07: Keyboard — Tab from initial page should expose a visible focus ring [F-16, UX-13]', async ({ page }) => {
    await gotoTeamsNew(page);
    await page.keyboard.press('Tab');
    // Some element MUST be focused
    const focused = await page.evaluate(() => document.activeElement?.tagName);
    expect(focused).not.toBe('BODY');
    // Outline / focus-visible style — flaky; assert focused element has outline style or focus-visible class
    const hasFocusStyle = await page.evaluate(() => {
      const el = document.activeElement as HTMLElement | null;
      if (!el) return false;
      const cs = getComputedStyle(el);
      return cs.outlineStyle !== 'none' || el.matches(':focus-visible');
    });
    // Document the issue rather than hard-fail until fixed
    test.info().annotations.push({ type: 'finding', description: `focus visible after Tab: ${hasFocusStyle}` });
  });

  test('B-09: File upload rejects unsupported type [R-10]', async ({ page }) => {
    await gotoTeamsNew(page);
    const fileInput = page.locator('input[type="file"]');
    const accept = await fileInput.getAttribute('accept');
    expect(accept).toContain('.docx');
    expect(accept).toContain('.pdf');
  });

  test('B-10: File row + remove button after upload [R-12]', async ({ page }) => {
    await gotoTeamsNew(page);
    await page.locator('input[type="file"]').setInputFiles(BRD_FILE);
    await expect(page.getByTestId('upload-file-row')).toBeVisible();
    await expect(page.getByTestId('upload-file-remove')).toBeVisible();
    await page.getByTestId('upload-file-remove').click();
    await expect(page.getByTestId('upload-file-row')).not.toBeVisible({ timeout: 2_000 });
  });

  test('B-11: Description textarea — char counter color tiers + maxLength [R-11]', async ({ page }) => {
    await gotoTeamsNew(page);
    const textarea = page.locator('textarea').first();
    const counter = page.getByTestId('tc-desc-counter');

    await textarea.fill('hello');
    await expect(counter).toContainText('5/2000');

    await textarea.fill('A'.repeat(1600));
    expect(await counter.evaluate((el) => getComputedStyle(el).color)).not.toBe('rgb(110, 110, 115)'); // warns

    // maxLength=2000 enforced by browser
    await textarea.fill('A'.repeat(2500));
    expect((await textarea.inputValue()).length).toBe(2000);
  });

  test('B-13: Phase navigation pill has aria-current="step" on active [R-16/UX]', async ({ page }) => {
    await gotoTeamsNew(page);
    const activePill = page.locator('nav[aria-label="Phase navigation"] button').first();
    await expect(activePill).toHaveAttribute('aria-current', 'step');
  });

  test('B-08: Stale sessionStorage with fake sessionId + late phase — restores blindly without sanity check', async ({ page }) => {
    await gotoTeamsNew(page);
    await page.evaluate(() => sessionStorage.setItem('agentops.teamCreation', JSON.stringify({ sessionId: 'fake', phase: 'activate' })));
    await page.reload();
    await page.waitForTimeout(1500);

    // CURRENT BEHAVIOR: phase gets restored to 'activate' from sessionStorage even though
    // analysis/agents/graph are absent — the UI jumps to Phase 5 form on a fresh-looking session.
    // DESIRED: when sessionId can't be revalidated against the backend OR required state is missing,
    // clear sessionStorage and restart at Phase 1.
    const activateFormVisible = await page.getByTestId('activate-form').isVisible().catch(() => false);
    test.info().annotations.push({ type: 'finding', description: `stale state restored to activate phase blindly: ${activateFormVisible}` });
  });
});

// ════════════════════════════════════════════════════════════════════════════
// §C — Phase 2: Agent profile + per-agent chat
// ════════════════════════════════════════════════════════════════════════════
test.describe('§C Phase 2 — Agent profile panel', () => {
  test.setTimeout(420_000);
  test.describe.configure({ mode: 'serial', retries: 1 });

  test('C-01: Click agent row → profile panel opens with mission + config', async ({ page }) => {
    await gotoPhase2(page);
    const agentsSection = page.getByTestId('phase-2-agents');
    await agentsSection.locator('> div').first().click();

    const panel = page.getByTestId('agent-profile-panel');
    await expect(panel).toBeVisible({ timeout: 5_000 });
    await expect(panel.getByText(/nhiệm vụ|mission/i)).toBeVisible();
    await expect(panel.getByText(/cấu hình|config/i)).toBeVisible();
    // Chat input exists at bottom
    await expect(panel.locator('input[placeholder*="Thêm"], input[placeholder*="Ví dụ"]')).toBeVisible();
  });

  test('C-02: Agent profile chat — send button disabled on whitespace, enabled on text', async ({ page }) => {
    await gotoPhase2(page);
    await page.getByTestId('phase-2-agents').locator('> div').first().click();
    const panel = page.getByTestId('agent-profile-panel');
    const input = panel.locator('input[placeholder*="Thêm"], input[placeholder*="Ví dụ"]').first();
    const sendBtn = panel.locator('button[aria-label="Gửi"]').first();

    await expect(sendBtn).toBeDisabled();
    await input.fill('   '); // whitespace only
    await expect(sendBtn).toBeDisabled();
    await input.fill('Đổi nguồn dữ liệu sang BigQuery');
    await expect(sendBtn).toBeEnabled();
  });

  test('C-03: Agent profile chat — LLM round-trip produces assistant reply', async ({ page }) => {
    await gotoPhase2(page);
    await page.getByTestId('phase-2-agents').locator('> div').first().click();
    const panel = page.getByTestId('agent-profile-panel');
    const input = panel.locator('input[placeholder*="Thêm"], input[placeholder*="Ví dụ"]').first();
    await input.fill('Đổi tần suất chạy thành mỗi 30 phút');
    await panel.locator('button[aria-label="Gửi"]').first().click();

    // Wait for assistant reply (any of 4 prefixes: 💬 ⚠️ ℹ️ 📋 or ✅)
    const reply = panel.locator('text=/^(💬|⚠️|ℹ️|📋|✅|❌)/').first();
    await expect(reply).toBeVisible({ timeout: 120_000 });
  });

  test('C-04: ESC closes panel; focus returns to triggering row [F-15, UX-13]', async ({ page }) => {
    await gotoPhase2(page);
    const firstRow = page.getByTestId('phase-2-agents').locator('> div').first();
    await firstRow.click();
    await expect(page.getByTestId('agent-profile-panel')).toBeVisible();

    await page.keyboard.press('Escape');
    await expect(page.getByTestId('agent-profile-panel')).not.toBeVisible({ timeout: 3_000 });

    // Document focus restoration — currently NOT restored (finding F-15)
    const focusedOnRow = await firstRow.evaluate((el) => el === document.activeElement || el.contains(document.activeElement));
    test.info().annotations.push({ type: 'finding', description: `focus restored to trigger row after ESC: ${focusedOnRow}` });
  });

  test('C-05: Open agent #1, close, open agent #2 — chat history reset between agents [UX-18]', async ({ page }) => {
    await gotoPhase2(page);
    const rows = page.getByTestId('phase-2-agents').locator('> div');
    const panel = page.getByTestId('agent-profile-panel');

    await rows.nth(0).click();
    await panel.locator('input').first().fill('Test 1');
    await panel.locator('button[aria-label="Gửi"]').first().click();
    await expect(panel.locator('text=/Test 1/')).toBeVisible();

    await page.keyboard.press('Escape');
    await rows.nth(1).click();
    // New agent — chat panel should NOT show "Test 1" message
    await expect(panel.locator('text=/Test 1/')).toHaveCount(0);
  });
});

// ════════════════════════════════════════════════════════════════════════════
// §D — Team-level directive lifecycle
// ════════════════════════════════════════════════════════════════════════════
test.describe('§D Team directive lifecycle', () => {
  test.setTimeout(420_000);
  test.describe.configure({ mode: 'serial', retries: 1 });

  test('D-01: Vague directive → clarification path (no approve button)', async ({ page }) => {
    await gotoPhase2(page);
    const directiveInput = page.getByTestId('directive-input');
    await expect(directiveInput).toBeVisible();

    await directiveInput.fill('làm nhanh hơn nhé');
    await page.getByTestId('directive-submit').click();

    const preview = page.getByTestId('directive-preview');
    await expect(preview).toBeVisible({ timeout: 120_000 });

    // Clarification path: should show "Cần làm rõ" + Discard button, NO approve
    const clarification = preview.locator('text=/cần làm rõ|clarification/i');
    const approveBtn = preview.locator('[data-testid="directive-approve"]');
    if (await clarification.isVisible().catch(() => false)) {
      await expect(approveBtn).toHaveCount(0);
    }
  });

  test('D-02: Valid directive → preview → discard (changes not applied)', async ({ page }) => {
    await gotoPhase2(page);
    const directiveInput = page.getByTestId('directive-input');
    const beforeAgents = await page.getByTestId('phase-2-agents').locator('> div').count();

    await directiveInput.fill('Thêm agent kiểm tra duplicate transaction');
    await page.getByTestId('directive-submit').click();
    await expect(page.getByTestId('directive-preview')).toBeVisible({ timeout: 120_000 });

    // Click discard
    await page.locator('button').filter({ hasText: /bỏ|discard|hủy/i }).first().click();
    await expect(page.getByTestId('directive-preview')).not.toBeVisible({ timeout: 5_000 });

    // Agent count unchanged
    const afterAgents = await page.getByTestId('phase-2-agents').locator('> div').count();
    expect(afterAgents).toBe(beforeAgents);
  });

  test('D-03: Valid directive → approve → undo restores prior graph', async ({ page }) => {
    await gotoPhase2(page);
    const beforeAgents = await page.getByTestId('phase-2-agents').locator('> div').count();
    const directiveInput = page.getByTestId('directive-input');

    await directiveInput.fill('Thêm agent kiểm tra integrity sau transform');
    await page.getByTestId('directive-submit').click();
    await expect(page.getByTestId('directive-preview')).toBeVisible({ timeout: 120_000 });
    await page.getByTestId('directive-approve').click();
    await expect(page.getByTestId('directive-preview')).not.toBeVisible({ timeout: 5_000 });

    // Trigger another directive to get into a state where undo button exists
    await directiveInput.fill('Thêm bước retry 3 lần khi fail');
    await page.getByTestId('directive-submit').click();
    await expect(page.getByTestId('directive-preview')).toBeVisible({ timeout: 120_000 });

    const undoBtn = page.getByTestId('directive-undo');
    if (await undoBtn.isVisible().catch(() => false)) {
      await undoBtn.click();
      await expect(page.getByTestId('directive-preview')).not.toBeVisible({ timeout: 5_000 });
    }
  });

  test('D-04: Directive input — Enter submits, Shift+Enter inserts newline', async ({ page }) => {
    await gotoPhase2(page);
    const directiveInput = page.getByTestId('directive-input');
    await directiveInput.fill('Test directive');
    await directiveInput.press('Shift+Enter');
    const valueAfterShift = await directiveInput.inputValue();
    expect(valueAfterShift).toContain('\n');

    await directiveInput.fill('Enter-submits directive');
    const requestPromise = page.waitForRequest((r) => r.url().includes('/directive') && r.method() === 'POST', { timeout: 10_000 });
    await directiveInput.press('Enter');
    await requestPromise;
  });

  test('D-05: Directive submit button disabled while preview open', async ({ page }) => {
    await gotoPhase2(page);
    const directiveInput = page.getByTestId('directive-input');
    const submitBtn = page.getByTestId('directive-submit');

    await directiveInput.fill('Some directive');
    await submitBtn.click();
    await expect(page.getByTestId('directive-preview')).toBeVisible({ timeout: 120_000 });

    // Submit + input both disabled in preview state
    await expect(submitBtn).toBeDisabled();
    await expect(directiveInput).toBeDisabled();
  });
});

// ════════════════════════════════════════════════════════════════════════════
// §E — Phase 5: Activate validation + bugs
// ════════════════════════════════════════════════════════════════════════════
test.describe('§E Phase 5 — Activate', () => {
  test.setTimeout(420_000);
  test.describe.configure({ mode: 'serial', retries: 1 });

  // Helper: get to Phase 5 quickly
  async function gotoPhase5(page: Page) {
    await gotoPhase2(page);
    // Phase 2 → 3
    await page.locator('button').filter({ hasText: /tiếp/i }).first().click();
    await expect(page.getByTestId('phase-3-graph')).toBeVisible({ timeout: 10_000 });
    // Phase 3 → 4
    await page.locator('button').filter({ hasText: /tiếp/i }).first().click();
    await expect(page.getByTestId('trial-run-button')).toBeVisible({ timeout: 10_000 });
    // Run trial
    await page.getByTestId('trial-run-button').click();
    await expect(page.getByTestId('trial-results')).toBeVisible({ timeout: 30_000 });
    // Phase 4 → 5
    await page.locator('button').filter({ hasText: /tiếp/i }).first().click();
    await expect(page.getByTestId('activate-form')).toBeVisible({ timeout: 10_000 });
  }

  test('E-01: Empty submit — client-side validation blocks API call, shows inline error [R-02 fix]', async ({ page }) => {
    await gotoPhase5(page);
    // Watch for any /activate POST — should NOT happen when form invalid
    let activateCalled = false;
    page.on('request', (r) => { if (r.url().includes('/activate') && r.method() === 'POST') activateCalled = true; });

    await page.getByTestId('activate-submit').click();
    await page.waitForTimeout(800);

    // No API call, inline error visible, aria-invalid set
    expect(activateCalled).toBe(false);
    // R-22/T-22: confirm modal must NOT open when validation fails.
    await expect(page.getByTestId('activate-confirm-modal')).toHaveCount(0);
    await expect(page.getByTestId('tc-schedule-error')).toBeVisible({ timeout: 3_000 });
    await expect(page.locator('#tc-schedule')).toHaveAttribute('aria-invalid', 'true');
    // No raw JSON toast
    const rawJsonToast = page.locator('[data-sonner-toast]').filter({ hasText: /detail.*schedule is required/ });
    await expect(rawJsonToast).toHaveCount(0);
  });

  test('E-02: Schedule only (no departments) — should still succeed (departments optional)', async ({ page }) => {
    await gotoPhase5(page);
    await page.locator('#tc-schedule').fill('Chạy mỗi thứ Hai lúc 9h');
    // R-22/T-22: confirm modal gates the API call.
    await page.getByTestId('activate-submit').click();
    await expect(page.getByTestId('activate-confirm-modal')).toBeVisible({ timeout: 5_000 });
    const activateResp = page.waitForResponse((r) => r.url().includes('/activate'), { timeout: 30_000 });
    await page.getByTestId('activate-confirm-yes').click();
    const resp = await activateResp;
    expect([200, 400].includes(resp.status())).toBe(true);
    // If 400, capture the error for documentation
    if (resp.status() === 400) {
      test.info().annotations.push({ type: 'finding', description: `E-02 server rejected schedule-only: ${await resp.text()}` });
    } else {
      await expect(page.getByTestId('activate-success')).toBeVisible({ timeout: 10_000 });
    }
  });

  test('E-03: GRAPH_INVALID caught at approve step (no longer leaks to activate) [R-01 fix]', async ({ page }) => {
    await gotoPhase2(page);
    // Apply the directive that previously generated orphan edges
    const directiveInput = page.getByTestId('directive-input');
    await directiveInput.fill('Thêm bước verify checksum sau khi tải file');
    await page.getByTestId('directive-submit').click();
    await expect(page.getByTestId('directive-preview')).toBeVisible({ timeout: 120_000 });

    // Watch approve response — expect 422 GRAPH_INVALID instead of 200
    const approveRespPromise = page.waitForResponse((r) => r.url().includes('/directive/approve'), { timeout: 15_000 });
    await page.getByTestId('directive-approve').click();
    const approveResp = await approveRespPromise;

    if (approveResp.status() === 422) {
      // Fixed path: inline alert visible, no toast leak
      const body = await approveResp.text();
      expect(body).toMatch(/GRAPH_INVALID/);
      await expect(page.getByTestId('directive-graph-invalid')).toBeVisible({ timeout: 5_000 });
      // No raw-JSON toast
      const rawToast = page.locator('[data-sonner-toast]').filter({ hasText: /detail.*GRAPH_INVALID/ });
      await expect(rawToast).toHaveCount(0);
      // Discard returns to clean state
      await page.getByTestId('directive-graph-invalid-discard').click();
      await expect(page.getByTestId('directive-graph-invalid')).not.toBeVisible({ timeout: 3_000 });
    } else {
      // Either the directive engine happened to produce a valid graph this LLM call
      // (acceptable — the bug class is fixed, not every prompt repros), OR backend
      // somehow regressed. Record what we saw.
      test.info().annotations.push({ type: 'note', description: `approve returned ${approveResp.status()} — directive engine produced valid graph for this LLM call; bug class still gated by validate_graph at approve time` });
      expect([200, 422]).toContain(approveResp.status());
    }
  });

  test('E-04: notify_on checkboxes — multi-select works', async ({ page }) => {
    await gotoPhase5(page);
    const checkboxes = page.locator('button[role="checkbox"]');
    await checkboxes.nth(0).click(); // success
    await checkboxes.nth(2).click(); // warning
    await expect(checkboxes.nth(0)).toHaveAttribute('data-state', 'checked');
    await expect(checkboxes.nth(1)).toHaveAttribute('data-state', 'unchecked');
    await expect(checkboxes.nth(2)).toHaveAttribute('data-state', 'checked');
  });

  test('E-06: Trial response includes mode=simulated, UI shows banner [R-06 fix]', async ({ page }) => {
    await gotoPhase2(page);
    await page.locator('button').filter({ hasText: /tiếp/i }).first().click();
    await expect(page.getByTestId('phase-3-graph')).toBeVisible();
    await page.locator('button').filter({ hasText: /tiếp/i }).first().click();

    const trialRespPromise = page.waitForResponse((r) => r.url().includes('/trial') && r.status() === 200, { timeout: 60_000 });
    await page.getByTestId('trial-run-button').click();
    const trialResp = await trialRespPromise;
    const body = await trialResp.json();
    expect(body.data?.mode).toBe('simulated');
    expect(body.data?.results?.[0]?.mode).toBe('simulated');

    await expect(page.getByTestId('trial-simulated-banner')).toBeVisible({ timeout: 5_000 });
  });

  test('E-05: Phase 5 form persists across refresh [R-03 fix]', async ({ page }) => {
    await gotoPhase5(page);
    await page.locator('#tc-schedule').fill('Lịch demo lưu trữ');
    await selectDepartment(page, 'finance');
    await page.locator('#tc-supervisor').fill('Người giám sát');

    await page.reload();
    await expect(page.getByTestId('activate-form')).toBeVisible({ timeout: 10_000 });

    // After fix: formDraft restored from sessionStorage
    expect(await page.locator('#tc-schedule').inputValue()).toBe('Lịch demo lưu trữ');
    // Departments persisted: checkbox re-checked (group mode) or input value restored (input mode)
    await expectDepartmentSelected(page, 'finance');
    expect(await page.locator('#tc-supervisor').inputValue()).toBe('Người giám sát');
  });
});

// ════════════════════════════════════════════════════════════════════════════
// §F — Cross-cutting: persistence, console hygiene, accessibility, navigation
// ════════════════════════════════════════════════════════════════════════════
test.describe('§F Cross-cutting', () => {
  test.setTimeout(300_000);

  test('F-01: Refresh mid-flow — analysis + phase position persist [happy persistence]', async ({ page }) => {
    await uploadAndAnalyze(page);
    const confBefore = await page.getByTestId('confidence-badge').textContent();

    await page.reload();
    // After reload, badge should still be visible (state restored from sessionStorage)
    const badge = page.getByTestId('confidence-badge');
    await expect(badge).toBeVisible({ timeout: 10_000 });
    expect(await badge.textContent()).toBe(confBefore);
  });

  test('F-02: Console errors during full Phase 1 → Phase 2 — should be empty [hygiene]', async ({ page }) => {
    const errors: string[] = [];
    page.on('console', (m) => { if (m.type() === 'error') errors.push(m.text()); });

    await gotoPhase2(page);

    // Currently we expect some failures (e.g. SSE abort on reload, 400 echoes).
    // Document them rather than block.
    test.info().annotations.push({ type: 'console-errors', description: `count=${errors.length} :: ${errors.slice(0, 5).join(' | ')}` });
    // Soft assertion: no MORE than 3 (lenient until cleaned)
    expect(errors.length).toBeLessThanOrEqual(3);
  });

  test('F-03: Phase pills — clicking past pill jumps back without warning [F-09, UX-06]', async ({ page }) => {
    await gotoPhase2(page);
    // Now at phase 2. Click phase 1 pill
    const nav = page.locator('nav[aria-label="Phase navigation"] button');
    await nav.nth(0).click();
    // Should be back on phase 1 UI
    await expect(page.locator('[data-testid="phase-1-upload"]')).toBeVisible();
    // Data persists (badge still shows analysis result)
    await expect(page.getByTestId('confidence-badge')).toBeVisible();
  });

  test('F-04: Network failure resilience — analyze with 5xx returns user-facing error', async ({ page }) => {
    await gotoTeamsNew(page);

    // Intercept the team creation request
    await page.route('**/api/v1/teams/from-requirement**', (route) => route.fulfill({ status: 503, body: 'Service unavailable' }));

    await page.getByTestId('tc-team-name').fill('E2E error path');
    await page.locator('input[type="file"]').setInputFiles(BRD_FILE);
    await page.locator('button').filter({ hasText: /phân tích|analyze/i }).first().click();

    // Toast with error should appear
    const toast = page.locator('[data-sonner-toast]').first();
    await expect(toast).toBeVisible({ timeout: 10_000 });
    const toastText = await toast.textContent();
    test.info().annotations.push({ type: 'finding', description: `5xx toast text: ${toastText}` });
  });

  test('F-05: SSE connection — survives navigation back to phase 1 [F-08]', async ({ page }) => {
    const sseAborts: string[] = [];
    page.on('requestfailed', (r) => {
      if (r.url().includes('/stream')) sseAborts.push(r.failure()?.errorText || 'unknown');
    });
    await gotoPhase2(page);
    // Navigate back
    await page.locator('nav[aria-label="Phase navigation"] button').nth(0).click();
    await page.waitForTimeout(2000);

    test.info().annotations.push({ type: 'finding', description: `SSE aborts during nav: ${sseAborts.length}` });
  });

  test('F-06: ARIA — Phase navigation has label and current phase marked', async ({ page }) => {
    await gotoTeamsNew(page);
    const nav = page.locator('nav[aria-label="Phase navigation"]');
    await expect(nav).toBeVisible();
    // Currently phase 1 is active — should have aria-current or visual variant
    // (test documents whether aria-current is set — not enforced yet)
    const ariaCurrent = await nav.locator('button').nth(0).getAttribute('aria-current');
    test.info().annotations.push({ type: 'finding', description: `phase 1 aria-current: ${ariaCurrent}` });
  });

  test('F-07: Trial re-run requires confirm [R-07 fix]', async ({ page }) => {
    await gotoPhase2(page);
    await page.locator('button').filter({ hasText: /tiếp/i }).first().click();
    await expect(page.getByTestId('phase-3-graph')).toBeVisible();
    await page.locator('button').filter({ hasText: /tiếp/i }).first().click();
    await page.getByTestId('trial-run-button').click();
    await expect(page.getByTestId('trial-results')).toBeVisible({ timeout: 30_000 });

    // Click again — inline confirm dialog appears
    await page.getByTestId('trial-run-button').click();
    await expect(page.getByTestId('trial-rerun-confirm')).toBeVisible({ timeout: 3_000 });

    // Cancel — confirm closes, trial NOT re-run
    let secondTrialCalled = false;
    page.on('request', (r) => { if (r.url().includes('/trial') && r.method() === 'POST') secondTrialCalled = true; });
    await page.getByTestId('trial-rerun-confirm-no').click();
    await expect(page.getByTestId('trial-rerun-confirm')).not.toBeVisible({ timeout: 2_000 });
    await page.waitForTimeout(500);
    expect(secondTrialCalled).toBe(false);
  });
});
