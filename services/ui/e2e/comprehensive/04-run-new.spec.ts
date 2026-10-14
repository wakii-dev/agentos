import { test, expect } from './fixtures/comprehensive.fixture';
import { writeFileSync, unlinkSync, mkdtempSync } from 'node:fs';
import { join } from 'node:path';
import { tmpdir } from 'node:os';

/**
 * Phase 2.3: Run New (/templates/:id/run)
 * Tests the wizard-based run creation form.
 * Uses existing active workflow which has enum, string, and file inputs.
 */

let workflowId: string;

test.describe('Run New /templates/:id/run', () => {
  test.beforeAll(async ({ authedRequest }) => {
    // Prefer a workflow known to expose multiple input types (enum + file + string)
    // — needed for "enum field renders" / "file upload" / etc. tests.
    // Try a known stable workflow first, then fall back to any workflow.
    // NOTE: Templates page shows ALL workflows regardless of status, so we don't
    // gate on status='active' — draft workflows are also reachable via /templates/:id/run.
    const KNOWN_RICH_WORKFLOWS = [
      'bank.reconciliation.v1',          // enum (bank_format) + file + string
      'finance.tax_reconciliation.v1',   // enum (chain) + string (tu_ngay/den_ngay)
      'finance.tax_reconciliation.v2',
      'contract_review.s4.v1',
      'customer_support.s5.v1',
    ];
    let enumOnly: string | undefined;
    for (const wfId of KNOWN_RICH_WORKFLOWS) {
      const detail = await authedRequest.get(`/api/workflows/${wfId}`);
      if (!detail.ok()) continue;
      const wf = await detail.json();
      const inputs = wf?.inputs ?? wf?.definition?.inputs ?? [];
      const hasEnum = Array.isArray(inputs) && inputs.some((i: any) => i?.type === 'enum');
      // The live/upload-mode toggle (button[role="switch"]) only renders for
      // SESSION-REQUIRING workflows (RunNew gates it on required_sessions). This
      // spec exercises that toggle + the offline-upload + "submit without sessions"
      // paths, so prefer a workflow with BOTH enum AND required_sessions (e.g.
      // finance.tax_reconciliation.v1). Fall back to enum-only, then any-with-inputs.
      const rs = wf?.required_sessions ?? wf?.definition?.required_sessions ?? [];
      const hasSessions = Array.isArray(rs) && rs.length > 0;
      if (hasEnum && hasSessions) { workflowId = wf.id; return; }
      if (hasEnum && !enumOnly) enumOnly = wf.id;
    }
    if (enumOnly) { workflowId = enumOnly; return; }
    // Fallback: any workflow with at least one input field (enum or string)
    const res = await authedRequest.get('/api/workflows');
    const workflows = await res.json();
    // Prefer workflows with inputs, then fall back to any workflow
    const withInputs = workflows.find((w: any) => {
      const inputs = w?.inputs ?? w?.definition?.inputs ?? [];
      return Array.isArray(inputs) && inputs.length > 0;
    });
    const any = withInputs ?? workflows[0];
    expect(any, 'No workflow found for testing').toBeTruthy();
    workflowId = any.id;
  });

  // ─── Form Layout ──────────────────────────────────────────────────────

  test.describe('Form Layout', () => {
    test('form renders with workflow name in header', async ({ page }) => {
      await page.goto(`/templates/${workflowId}/run`);
      const header = page.locator('h1');
      await expect(header).toBeVisible({ timeout: 15_000 });
      await expect(header).toContainText(/./);
    });

    test('wizard step indicator renders', async ({ page }) => {
      await page.goto(`/templates/${workflowId}/run`);
      const wizard = page.locator('nav[aria-label="Tiến trình"]');
      await expect(wizard).toBeVisible({ timeout: 15_000 });
      const stepButtons = wizard.locator('button');
      expect(await stepButtons.count()).toBeGreaterThanOrEqual(2);
    });

    test('live mode toggle renders and is functional', async ({ page }) => {
      await page.goto(`/templates/${workflowId}/run`);
      const toggle = page.locator('button[role="switch"]');
      await expect(toggle).toBeVisible({ timeout: 15_000 });
      await expect(toggle).toHaveAttribute('aria-checked', 'true');
      await toggle.click();
      await expect(toggle).toHaveAttribute('aria-checked', 'false');
    });

    test('breadcrumb navigation links present', async ({ page }) => {
      await page.goto(`/templates/${workflowId}/run`);
      const breadcrumb = page.locator('nav[aria-label="breadcrumb"]');
      await expect(breadcrumb).toBeVisible({ timeout: 15_000 });
      // Should have link to dashboard
      await expect(breadcrumb.locator('a[href="/dashboard"]')).toBeVisible();
      // Should have at least one link to templates
      await expect(breadcrumb.locator('a[href="/templates"]').first()).toBeVisible();
    });
  });

  // ─── Field Types ──────────────────────────────────────────────────────

  test.describe('Field Types', () => {
    test('input fields render based on workflow inputs schema', async ({ page }) => {
      await page.goto(`/templates/${workflowId}/run`);
      await expect(page.locator('nav[aria-label="Tiến trình"]')).toBeVisible({ timeout: 15_000 });
      const anyField = page.locator('[id^="inp-"]').first();
      await expect(anyField).toBeVisible({ timeout: 10_000 });
    });

    test('enum field renders as select dropdown', async ({ page }) => {
      await page.goto(`/templates/${workflowId}/run`);
      await expect(page.locator('nav[aria-label="Tiến trình"]')).toBeVisible({ timeout: 15_000 });
      // Find any combobox (enum fields render as Radix Select with role=combobox)
      const selectTrigger = page.locator('button[role="combobox"]').first();
      await expect(selectTrigger).toBeVisible({ timeout: 10_000 });
      await selectTrigger.click();
      const option = page.getByRole('option').first();
      await expect(option).toBeVisible({ timeout: 5_000 });
      await option.click();
    });

    test('file upload field renders in offline mode', async ({ page }) => {
      await page.goto(`/templates/${workflowId}/run`);
      await expect(page.locator('nav[aria-label="Tiến trình"]')).toBeVisible({ timeout: 15_000 });
      // Switch to offline mode
      const toggle = page.locator('button[role="switch"]');
      await toggle.click();
      await expect(toggle).toHaveAttribute('aria-checked', 'false');
      // Navigate to files step
      const nextBtn = page.getByRole('button', { name: /tiếp/i });
      await nextBtn.click();
      // File input should be present
      const fileDrop = page.locator('input[type="file"]').first();
      await expect(fileDrop).toBeAttached({ timeout: 10_000 });
    });
  });

  // ─── Submission ───────────────────────────────────────────────────────

  test.describe('Submission', () => {
    test('submit creates run → redirects to /runs/:id', async ({ page }) => {
      await page.goto(`/templates/${workflowId}/run`);
      await expect(page.locator('nav[aria-label="Tiến trình"]')).toBeVisible({ timeout: 15_000 });

      // Mock all APIs for a clean submission flow
      await page.route('**/api/uploads', async (route) => {
        await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ id: 'f1', filename: 'test.xlsx', path: '/uploads/f1' }) });
      });
      await page.route('**/api/uploads/preview', async (route) => {
        await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ suggested_mapping: { cqt: {}, bi: {} }, detected: { cqt_files: [] }, targets: { cqt: [] } }) });
      });
      const fakeRunId = 'e2e-fake-run-id';
      await page.route('**/api/runs', async (route) => {
        if (route.request().method() === 'POST') {
          await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ run_id: fakeRunId }) });
        } else {
          await route.continue();
        }
      });

      // Use offline mode
      const toggle = page.locator('button[role="switch"]');
      await toggle.click();

      // Navigate through all wizard steps clicking "Tiếp theo" until we reach confirm
      for (let i = 0; i < 5; i++) {
        const next = page.getByRole('button', { name: /tiếp/i });
        if (await next.isVisible().catch(() => false)) {
          await next.click();
          // Upload files if on file step
          const fileInput = page.locator('input[type="file"]').first();
          if (await fileInput.isVisible({ timeout: 1000 }).catch(() => false)) {
            const tmpDir = mkdtempSync(join(tmpdir(), 'e2e-'));
            const tmpFile = join(tmpDir, `test.xlsx`);
            writeFileSync(tmpFile, Buffer.from('PK\x03\x04'));
            await fileInput.setInputFiles(tmpFile);
            try { unlinkSync(tmpFile); } catch {}
          }
        } else break;
      }

      // Click start button on confirm step
      const startBtn = page.getByRole('button', { name: /bắt đầu/i });
      await expect(startBtn).toBeVisible({ timeout: 5_000 });
      await startBtn.click();

      // Should redirect to /runs/:id
      await page.waitForURL(`**/runs/${fakeRunId}`, { timeout: 10_000 });
      expect(page.url()).toContain(`/runs/${fakeRunId}`);
    });

    test('loading state visible during submission', async ({ page }) => {
      await page.goto(`/templates/${workflowId}/run`);
      await expect(page.locator('nav[aria-label="Tiến trình"]')).toBeVisible({ timeout: 15_000 });

      await page.route('**/api/uploads', async (route) => {
        await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ id: 'f1', filename: 'test.xlsx', path: '/uploads/f1' }) });
      });
      await page.route('**/api/uploads/preview', async (route) => {
        await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ suggested_mapping: { cqt: {}, bi: {} }, detected: { cqt_files: [] }, targets: { cqt: [] } }) });
      });
      // Delay the run POST so the Start button's disabled/loading state is observable.
      await page.route('**/api/runs', async (route) => {
        if (route.request().method() === 'POST') {
          await new Promise((r) => setTimeout(r, 2000));
          await route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ run_id: 'fake-id' }) });
        } else {
          await route.continue();
        }
      });

      // Offline mode
      await page.locator('button[role="switch"]').click();

      // Advance to the confirm step, uploading a file on the file step (same as the
      // happy-path submit test) so the real Start button is reached, not a stray
      // button matching /chạy/.
      for (let i = 0; i < 5; i++) {
        const next = page.getByRole('button', { name: /tiếp/i });
        if (await next.isVisible().catch(() => false)) {
          await next.click();
          const fileInput = page.locator('input[type="file"]').first();
          if (await fileInput.isVisible({ timeout: 1000 }).catch(() => false)) {
            const tmpDir = mkdtempSync(join(tmpdir(), 'e2e-'));
            const tmpFile = join(tmpDir, 'test.xlsx');
            writeFileSync(tmpFile, Buffer.from('PK\x03\x04'));
            await fileInput.setInputFiles(tmpFile);
            try { unlinkSync(tmpFile); } catch {}
          }
        } else break;
      }

      const startBtn = page.getByRole('button', { name: /bắt đầu chạy/i });
      await expect(startBtn).toBeVisible({ timeout: 5_000 });
      await startBtn.click();
      // After click the label flips to "Đang khởi tạo..." and the button is
      // disabled while the (delayed) POST is in flight — match either label.
      const loadingBtn = page.getByRole('button', { name: /đang khởi tạo|bắt đầu chạy/i });
      await expect(loadingBtn).toBeDisabled({ timeout: 3_000 });
    });

    test('back button returns to previous step', async ({ page }) => {
      await page.goto(`/templates/${workflowId}/run`);
      await expect(page.locator('nav[aria-label="Tiến trình"]')).toBeVisible({ timeout: 15_000 });

      // Switch to offline mode (more steps)
      const toggle = page.locator('button[role="switch"]');
      await toggle.click();

      // Go to next step
      const nextBtn = page.getByRole('button', { name: /tiếp/i });
      await nextBtn.click();

      // Back button should be visible
      const backBtn = page.getByRole('button', { name: /quay lại/i });
      await expect(backBtn).toBeVisible({ timeout: 5_000 });
      await backBtn.click();

      // Should be back on step 1
      const currentStep = page.locator('nav[aria-label="Tiến trình"] button[aria-current="step"]');
      await expect(currentStep).toContainText('1');
    });
  });

  // ─── Negative Tests ───────────────────────────────────────────────────

  test.describe('Negative', () => {
    // [NEG] Submit with sessions missing → error toast
    test('[NEG] submit without sessions ready shows error', async ({ page }) => {
      await page.goto(`/templates/${workflowId}/run`);
      await expect(page.locator('nav[aria-label="Tiến trình"]')).toBeVisible({ timeout: 15_000 });

      // Mock sessions API to return empty
      await page.route('**/api/sessions', async (route) => {
        await route.fulfill({ status: 200, contentType: 'application/json', body: '[]' });
      });

      // Navigate to confirm step in live mode
      const nextBtn = page.getByRole('button', { name: /tiếp/i });
      await nextBtn.click();

      // Try to start
      const startBtn = page.getByRole('button', { name: /bắt đầu|chạy/i });
      if (await startBtn.isVisible().catch(() => false)) {
        await startBtn.click();
        // Error toast should appear
        const toast = page.locator('[data-sonner-toast]');
        await expect(toast).toBeVisible({ timeout: 5_000 });
      }
    });

    // [NEG] File upload > 50MB → error (server rejects with 413)
    test('[NEG] file upload > 50MB triggers error', async ({ page }) => {
      await page.goto(`/templates/${workflowId}/run`);
      await expect(page.locator('nav[aria-label="Tiến trình"]')).toBeVisible({ timeout: 15_000 });

      // Set up route mock BEFORE triggering upload
      await page.route('**/api/uploads', async (route) => {
        await route.fulfill({
          status: 413,
          contentType: 'application/json',
          body: JSON.stringify({ detail: 'File too large. Maximum size is 50MB.' }),
        });
      });

      // Track page errors (unhandled rejection from upload failure)
      const pageErrors: string[] = [];
      page.on('pageerror', (e) => pageErrors.push(e.message));

      // Switch to offline mode
      const toggle = page.locator('button[role="switch"]');
      await toggle.click();

      // Navigate to files step
      const nextBtn = page.getByRole('button', { name: /tiếp/i });
      await nextBtn.click();

      // Upload a file (server rejects via mock)
      const fileInput = page.locator('input[type="file"]').first();
      await expect(fileInput).toBeAttached({ timeout: 10_000 });
      const tmpDir = mkdtempSync(join(tmpdir(), 'e2e-'));
      const tmpFile = join(tmpDir, 'large-file.xlsx');
      writeFileSync(tmpFile, Buffer.alloc(1024));
      try {
        await fileInput.setInputFiles(tmpFile);
        // Wait for the error to propagate (toast or page error)
        await page.evaluate(() => new Promise(r => setTimeout(r, 3000)));
        // Either a toast appears OR a page error is thrown (unhandled rejection)
        const toast = page.locator('[data-sonner-toast]');
        const toastVisible = await toast.isVisible().catch(() => false);
        const hasPageError = pageErrors.some(e => /413|too large/i.test(e));
        expect(toastVisible || hasPageError, 'Expected error toast or page error from 413 rejection').toBe(true);
      } finally {
        try { unlinkSync(tmpFile); } catch {}
      }
    });

    // [NEG] File upload wrong format (.exe) → rejected by accept attribute
    test('[NEG] file upload wrong format (.exe) rejected by accept attribute', async ({ page }) => {
      await page.goto(`/templates/${workflowId}/run`);
      await expect(page.locator('nav[aria-label="Tiến trình"]')).toBeVisible({ timeout: 15_000 });

      // Switch to offline mode
      const toggle = page.locator('button[role="switch"]');
      await toggle.click();

      // Navigate to files step
      const nextBtn = page.getByRole('button', { name: /tiếp/i });
      await nextBtn.click();

      // Verify file input has accept attribute that excludes .exe
      const fileInput = page.locator('input[type="file"]').first();
      await expect(fileInput).toBeAttached({ timeout: 10_000 });
      const accept = await fileInput.getAttribute('accept');
      expect(accept).toBeTruthy();
      expect(accept).not.toContain('.exe');
      expect(accept).toMatch(/\.(xlsx|xls|csv|pdf|mt940)/);
    });

    // [NEG] Special characters in text input → no XSS
    test('[NEG] special chars in text input escaped, no XSS', async ({ page }) => {
      await page.goto(`/templates/${workflowId}/run`);
      await expect(page.locator('nav[aria-label="Tiến trình"]')).toBeVisible({ timeout: 15_000 });

      // Find a text input field
      const textInput = page.locator('input[id^="inp-"]:not([type="file"])').first();
      await expect(textInput).toBeVisible({ timeout: 10_000 });

      const xssPayload = '<script>alert(1)</script>';
      await textInput.fill(xssPayload);
      await textInput.blur();

      // Value stored as text, not executed
      await expect(textInput).toHaveValue(xssPayload);

      // No dialog should fire
      let alertFired = false;
      page.on('dialog', () => { alertFired = true; });
      await page.evaluate(() => new Promise(r => setTimeout(r, 500)));
      expect(alertFired).toBe(false);
    });
  });
});
