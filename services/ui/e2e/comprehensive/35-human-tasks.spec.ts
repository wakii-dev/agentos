import { test, expect } from './fixtures/comprehensive.fixture';
import { assertPageLoads, assertNoConsoleErrors } from './helpers/assertions';

/**
 * Phase 8.x: Human Tasks (/tasks)
 *
 * The screen (src/pages-next/HumanTasks.tsx) lists pending human-in-the-loop
 * tasks fetched from GET /api/v1/tasks/pending (polled every 5s). Each task is a
 * card with a title (<h3>), a task_type chip, an input form, and a Submit button
 * that POSTs to /api/v1/tasks/{id}/complete. On a fresh tenant the list is
 * usually empty, so live tests tolerate "heading OR empty-state"; the data-driven
 * interaction test mocks the pending endpoint with realistic JSON.
 *
 * Reachable by the lane-default finance.lead user — no storageState override.
 * Text assertions tolerate BOTH Vietnamese and English via regex.
 */

// human_tasks.title — "Tác vụ chờ xử lý" (vi) / "Pending Tasks" (en)
const TITLE_RE = /tác vụ chờ xử lý|pending tasks/i;
// human_tasks.empty — "Không có tác vụ nào đang chờ." / "No pending tasks."
const EMPTY_RE = /không có tác vụ nào đang chờ|no pending tasks/i;
// human_tasks.submit — "Gửi" (vi) / "Submit" (en)
const SUBMIT_RE = /^(gửi|submit)$/i;
// error-boundary fallback text (must NOT appear)
const ERROR_BOUNDARY_RE = /đã xảy ra lỗi|something went wrong|unexpected error/i;

const MOCK_TASKS = [
  {
    id: 'task-otp-001',
    task_type: 'otp_input',
    title: 'Nhập mã OTP cổng thanh toán',
    description: 'Vui lòng nhập mã OTP vừa gửi đến điện thoại để tiếp tục phiên đăng nhập.',
    input_fields: [
      { name: 'otp_code', label: 'Mã OTP', type: 'text', required: true },
    ],
    status: 'pending',
    agent_id: 'an_tai_xuat_portal',
    recording_id: 'rec_uc6portaldemo',
    step_seq: 2,
    created_at: '2026-06-15T09:00:00Z',
    expires_at: null,
  },
  {
    id: 'task-cred-002',
    task_type: 'credential',
    title: 'Cung cấp thông tin đăng nhập cổng đối soát',
    description: 'Nhập tài khoản và mật khẩu để agent đăng nhập cổng đối tác.',
    input_fields: [
      { name: 'username', label: 'Tên đăng nhập', type: 'text', required: true },
      { name: 'password', label: 'Mật khẩu', type: 'password', required: true },
    ],
    status: 'pending',
    agent_id: 'an_quang',
    recording_id: null,
    step_seq: null,
    created_at: '2026-06-15T09:05:00Z',
    expires_at: null,
  },
];

test.describe('Human Tasks /tasks', () => {
  // ─── Smoke / health ────────────────────────────────────────────────────

  test('renders without console errors', async ({ page }) => {
    const checkErrors = assertNoConsoleErrors(page);
    await assertPageLoads(page, '/tasks');
    // Primary landmark: the page <h1> with the pending-tasks title.
    await expect(page.getByRole('heading', { name: TITLE_RE })).toBeVisible({ timeout: 15_000 });
    checkErrors();
  });

  test('shows the key UI', async ({ page }) => {
    await page.goto('/tasks');
    await page.waitForLoadState('domcontentloaded');
    // The screen's main element is the heading; below it is either the empty-state
    // message or a list of task cards. On a fresh tenant the list is typically
    // empty, so accept heading visible AND (empty-state OR a task card <h3>).
    const heading = page.getByRole('heading', { name: TITLE_RE });
    await expect(heading).toBeVisible({ timeout: 15_000 });

    const emptyState = page.getByText(EMPTY_RE);
    // Task cards render their title in an <h3> (the page title is the <h1>), so a
    // role-based locator is stable across CSS refactors — avoid coupling to the
    // Tailwind container class (div.space-y-4) which is an implementation detail.
    const taskCardTitle = page.getByRole('heading', { level: 3 });
    await expect(emptyState.or(taskCardTitle).first()).toBeVisible({ timeout: 15_000 });
  });

  test('no error boundary', async ({ page }) => {
    await page.goto('/tasks');
    await page.waitForLoadState('domcontentloaded');
    // Wait for the real content to settle before asserting the fallback is absent.
    await expect(page.getByRole('heading', { name: TITLE_RE })).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText(ERROR_BOUNDARY_RE)).toHaveCount(0);
  });

  // ─── Data-driven interaction (mocked pending endpoint) ──────────────────

  test('renders task cards with title, type and submit form from data', async ({ page }) => {
    await page.route('**/api/v1/tasks/pending', (route) => {
      if (route.request().method() === 'GET') {
        route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(MOCK_TASKS) });
      } else {
        route.continue();
      }
    });

    await page.goto('/tasks');
    await page.waitForLoadState('domcontentloaded');

    // Both mocked task titles render as card headings.
    await expect(page.getByRole('heading', { name: /nhập mã otp cổng thanh toán/i })).toBeVisible({ timeout: 15_000 });
    await expect(page.getByRole('heading', { name: /cung cấp thông tin đăng nhập cổng đối soát/i })).toBeVisible({ timeout: 10_000 });

    // The card surfaces the task_type chip text.
    await expect(page.getByText('otp_input', { exact: true })).toBeVisible({ timeout: 10_000 });

    // The dynamic input field (aria-label = field.label) is rendered and editable.
    const otpInput = page.getByLabel('Mã OTP', { exact: true });
    await expect(otpInput).toBeVisible({ timeout: 10_000 });
    await otpInput.fill('123456');
    await expect(otpInput).toHaveValue('123456', { timeout: 10_000 });

    // Each card has a Submit button (human_tasks.submit).
    const submitButtons = page.getByRole('button', { name: SUBMIT_RE });
    await expect(submitButtons.first()).toBeVisible({ timeout: 10_000 });
    expect(await submitButtons.count()).toBeGreaterThanOrEqual(2);
  });

  test('submitting a task POSTs to the complete endpoint', async ({ page }) => {
    await page.route('**/api/v1/tasks/pending', (route) => {
      if (route.request().method() === 'GET') {
        route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(MOCK_TASKS) });
      } else {
        route.continue();
      }
    });

    let completeCalled = false;
    let completedBody: unknown = null;
    // Complete is POST /api/v1/tasks/{id}/complete with { response_data: {...} }.
    await page.route('**/api/v1/tasks/*/complete', (route) => {
      if (route.request().method() === 'POST') {
        completeCalled = true;
        try {
          completedBody = route.request().postDataJSON();
        } catch {
          completedBody = null;
        }
        route.fulfill({
          status: 200,
          contentType: 'application/json',
          body: JSON.stringify({ ok: true, task_id: 'task-otp-001' }),
        });
      } else {
        route.continue();
      }
    });

    await page.goto('/tasks');
    await page.waitForLoadState('domcontentloaded');

    // Fill the required OTP field, then submit the first card's form.
    const otpInput = page.getByLabel('Mã OTP', { exact: true });
    await expect(otpInput).toBeVisible({ timeout: 15_000 });
    await otpInput.fill('654321');

    await page.getByRole('button', { name: SUBMIT_RE }).first().click();

    await expect.poll(() => completeCalled, { timeout: 10_000 }).toBe(true);
    // The submitted payload carries the field value under response_data.
    expect(JSON.stringify(completedBody)).toContain('654321');
  });

  // ─── Empty state (mocked empty list) ────────────────────────────────────

  test('shows empty-state message when no pending tasks', async ({ page }) => {
    await page.route('**/api/v1/tasks/pending', (route) => {
      if (route.request().method() === 'GET') {
        route.fulfill({ status: 200, contentType: 'application/json', body: '[]' });
      } else {
        route.continue();
      }
    });

    await page.goto('/tasks');
    await page.waitForLoadState('domcontentloaded');

    await expect(page.getByRole('heading', { name: TITLE_RE })).toBeVisible({ timeout: 15_000 });
    await expect(page.getByText(EMPTY_RE)).toBeVisible({ timeout: 10_000 });
  });
});
