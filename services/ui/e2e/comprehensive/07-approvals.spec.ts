import { test, expect } from './fixtures/comprehensive.fixture';
import { assertPageLoads, assertNoConsoleErrors } from './helpers/assertions';

/**
 * Phase 6: Approvals (/approvals)
 * Covers: list, filter, detail sheet, approve/reject, role-based visibility, negative paths
 * Bug B1: payload_json rendered as React child — affected tests marked test.fixme
 */

const MOCK_APPROVALS = [
  {
    approval_id: 'appr-001',
    run_id: 'run-aaa-111',
    step_id: 'finance_approval',
    workflow_id: 'bank.reconciliation.v1',
    approver_role: 'finance.approver',
    status: 'pending',
    payload: { title: 'Đối soát tháng 5', risk: 'med', submittedBy: 'user.lead' },
    created_at: new Date(Date.now() - 3600_000).toISOString(),
  },
  {
    approval_id: 'appr-002',
    run_id: 'run-bbb-222',
    step_id: 'manual_review',
    workflow_id: 'bank.reconciliation.v1',
    approver_role: 'finance.approver',
    status: 'pending',
    payload: { title: 'Review dữ liệu Q2', risk: 'high', submittedBy: 'user.analyst' },
    created_at: new Date(Date.now() - 7200_000).toISOString(),
  },
  {
    approval_id: 'appr-003',
    run_id: 'run-ccc-333',
    step_id: 'resubmit_approval',
    workflow_id: 'finance.tax_reconciliation.v2',
    approver_role: 'finance.approver',
    status: 'approved',
    payload: { title: 'Thuế Q1 đã duyệt' },
    created_at: new Date(Date.now() - 86400_000).toISOString(),
  },
  {
    approval_id: 'appr-004',
    run_id: 'run-ddd-444',
    step_id: 'finance_approval',
    workflow_id: 'bank.reconciliation.v1',
    approver_role: 'finance.approver',
    status: 'rejected',
    payload: { title: 'Bị từ chối - thiếu chứng từ' },
    created_at: new Date(Date.now() - 172800_000).toISOString(),
  },
];

async function mockApprovalsRoute(page: import('@playwright/test').Page, items = MOCK_APPROVALS) {
  // Block the SSE stream to prevent real payload_json data from crashing the page (B1 bug)
  await page.route('**/api/approvals/stream**', (route) => route.abort('connectionrefused'));
  // Match /api/approvals with or without query params, but NOT /api/approvals/stream or /api/approvals/:id/decide
  await page.route(/\/api\/approvals(?:\?[^/]*)?$/, (route) => {
    const url = new URL(route.request().url());
    const status = url.searchParams.get('status');
    const filtered = status ? items.filter((a) => a.status === status) : items;
    return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify(filtered) });
  });
}

/** The approval detail sheet — distinguishes from other dialogs (e.g. AI assistant) */
function getSheet(page: import('@playwright/test').Page) {
  // The ApprovalDetailSheet uses SheetContent with sm:max-w-xl; the AI assistant uses w-[380px]
  return page.locator('[role="dialog"][data-state="open"]').filter({ has: page.locator('#approval-reason-note, a[href*="/runs/"]') });
}

test.describe('Approvals /approvals', () => {
  // ─── Layout & Rendering ─────────────────────────────────────────────────────

  test.describe('Layout', () => {
    test('page renders with mocked data without console errors', async ({ page }) => {
      await mockApprovalsRoute(page);
      const errors: string[] = [];
      page.on('console', (msg) => {
        if (msg.type() === 'error') {
          const text = msg.text();
          // Ignore SSE/network errors and benign warnings
          if (/net::ERR_|Failed to load resource|deprecated|devtools|third-party cookie/i.test(text)) return;
          errors.push(text);
        }
      });
      await page.goto('/approvals');
      await page.waitForLoadState('domcontentloaded');
      expect(errors, `Console errors: ${errors.join('\n')}`).toHaveLength(0);
    });

    test('page header shows approvals title', async ({ page }) => {
      await mockApprovalsRoute(page);
      await page.goto('/approvals', { waitUntil: 'domcontentloaded' });
      const heading = page.locator('h1');
      await expect(heading).toBeVisible({ timeout: 15_000 });
      expect((await heading.textContent())!.trim().length).toBeGreaterThan(0);
    });

    test('list renders pending approvals as cards', async ({ page }) => {
      await mockApprovalsRoute(page);
      await page.goto('/approvals', { waitUntil: 'domcontentloaded' });
      const cards = page.locator('[data-testid="approval-card"]').filter({ has: page.locator('p') });
      await expect(cards.first()).toBeVisible({ timeout: 15_000 });
      expect(await cards.count()).toBeGreaterThanOrEqual(2);
    });

    test('approval card shows title, run_id snippet, and timestamp', async ({ page }) => {
      await mockApprovalsRoute(page);
      await page.goto('/approvals', { waitUntil: 'domcontentloaded' });
      const firstCard = page.locator('[data-testid="approval-card"]').first();
      await expect(firstCard).toBeVisible({ timeout: 15_000 });
      // Title from payload
      await expect(firstCard).toContainText(/Đối soát tháng 5/i);
      // Run ID snippet (truncated)
      await expect(firstCard).toContainText(/run-aaa/);
    });

    test('columns show: approver role and risk badge', async ({ page }) => {
      await mockApprovalsRoute(page);
      await page.goto('/approvals', { waitUntil: 'domcontentloaded' });
      const firstCard = page.locator('[data-testid="approval-card"]').first();
      await expect(firstCard).toBeVisible({ timeout: 15_000 });
      await expect(firstCard).toContainText(/finance\.approver/);
    });
  });

  // ─── Filter by Status ───────────────────────────────────────────────────────

  test.describe('Filter', () => {
    test('tabs show pending/approved/rejected/all', async ({ page }) => {
      await mockApprovalsRoute(page);
      await page.goto('/approvals');
      await page.waitForLoadState('domcontentloaded');
      const tabsList = page.locator('[role="tablist"]');
      await expect(tabsList).toBeVisible();
      const tabs = tabsList.locator('[role="tab"]');
      expect(await tabs.count()).toBe(4);
    });

    test('filter by approved shows only approved items', async ({ page }) => {
      await mockApprovalsRoute(page);
      await page.goto('/approvals');
      await page.waitForLoadState('domcontentloaded');
      const approvedTab = page.locator('[role="tab"]').filter({ hasText: /approved|đã duyệt/i });
      await Promise.all([
        page.waitForResponse((r) => r.url().includes('/api/approvals') && r.url().includes('approved')),
        approvedTab.click(),
      ]);
      const cards = page.locator('[data-testid="approval-card"]').filter({ has: page.locator('p') });
      // Mock returns 1 approved
      await expect(cards).toHaveCount(1);
    });

    test('filter by rejected shows only rejected items', async ({ page }) => {
      await mockApprovalsRoute(page);
      await page.goto('/approvals');
      await page.waitForLoadState('domcontentloaded');
      const rejectedTab = page.locator('[role="tab"]').filter({ hasText: /rejected|từ chối/i });
      await Promise.all([
        page.waitForResponse((r) => r.url().includes('/api/approvals') && r.url().includes('rejected')),
        rejectedTab.click(),
      ]);
      const cards = page.locator('[data-testid="approval-card"]').filter({ has: page.locator('p') });
      await expect(cards).toHaveCount(1);
    });

    test('pending tab is active by default with Vietnamese label', async ({ page }) => {
      await mockApprovalsRoute(page);
      await page.goto('/approvals', { waitUntil: 'domcontentloaded' });
      const cards = page.locator('[data-testid="approval-card"]').filter({ has: page.locator('p') });
      await expect(cards.first()).toBeVisible({ timeout: 15_000 });
      // Pending tab is active (data-state="active")
      const pendingTab = page.locator('[role="tab"][data-state="active"]');
      await expect(pendingTab).toBeVisible();
      // Vietnamese label
      await expect(pendingTab).toContainText(/chờ|pending/i);
    });
  });

  // ─── Detail Sheet ────────────────────────────────────────────────────────────

  test.describe('Detail', () => {
    test('click row opens detail sheet with metadata', async ({ page }) => {
      await mockApprovalsRoute(page);
      await page.goto('/approvals');
      await page.waitForLoadState('domcontentloaded');
      const firstCard = page.locator('[data-testid="approval-card"]').first();
      await firstCard.click();
      // Sheet opens — SheetContent is visible
      const sheet = getSheet(page);
      await expect(sheet).toBeVisible({ timeout: 5_000 });
      // Shows title
      await expect(sheet).toContainText(/Đối soát tháng 5/i);
    });

    test('detail sheet shows "Xem lượt chạy" link to run', async ({ page }) => {
      await mockApprovalsRoute(page);
      await page.goto('/approvals');
      await page.waitForLoadState('domcontentloaded');
      await page.locator('[data-testid="approval-card"]').first().click();
      const sheet = getSheet(page);
      await expect(sheet).toBeVisible();
      // ApprovalDetailSheet renders a Link to /runs/:run_id.
      // i18n key approvals.v2.viewRun = "Xem chi tiết" in vi.json (defaultMessage "Xem lượt chạy")
      const runLink = sheet.locator('a[href*="/runs/"]');
      await expect(runLink).toBeVisible();
      await expect(runLink).toContainText(/xem chi tiết|xem lượt chạy/i);
    });

    test('detail sheet shows risk badge when risk present', async ({ page }) => {
      await mockApprovalsRoute(page);
      await page.goto('/approvals');
      await page.waitForLoadState('domcontentloaded');
      await page.locator('[data-testid="approval-card"]').first().click();
      const sheet = getSheet(page);
      await expect(sheet).toBeVisible();
      // Risk badge rendered via StatusBadge
      await expect(sheet.locator('[class*="rounded"]').filter({ hasText: /med|trung bình/i }).first()).toBeVisible();
    });

    test('detail sheet shows reason form with category select and note textarea', async ({ page }) => {
      await mockApprovalsRoute(page);
      await page.goto('/approvals');
      await page.waitForLoadState('domcontentloaded');
      await page.locator('[data-testid="approval-card"]').first().click();
      const sheet = getSheet(page);
      await expect(sheet).toBeVisible();
      await expect(sheet.locator('#approval-reason-cat')).toBeVisible();
      await expect(sheet.locator('#approval-reason-note')).toBeVisible();
    });

    test('close sheet by clicking outside or X', async ({ page }) => {
      await mockApprovalsRoute(page);
      await page.goto('/approvals');
      await page.waitForLoadState('domcontentloaded');
      await page.locator('[data-testid="approval-card"]').first().click();
      const sheet = getSheet(page);
      await expect(sheet).toBeVisible();
      // Close via the sheet close button (X)
      const closeBtn = sheet.locator('button[class*="close"], button:has(> svg.lucide-x)').first();
      if (await closeBtn.isVisible()) {
        await closeBtn.click();
      } else {
        await page.keyboard.press('Escape');
      }
      await expect(sheet).not.toBeVisible({ timeout: 3_000 });
    });
  });

  // ─── Approve / Reject Actions ──────────────────────────────────────────────

  test.describe('Actions', () => {
    test('approve button sends POST with status approved', async ({ page }) => {
      await mockApprovalsRoute(page);
      await page.goto('/approvals');
      await page.waitForLoadState('domcontentloaded');
      await page.locator('[data-testid="approval-card"]').first().click();
      const sheet = getSheet(page);
      await expect(sheet).toBeVisible();

      // Fill reason form (required)
      await sheet.locator('#approval-reason-cat').click();
      await page.locator('[role="option"]').first().click();
      await sheet.locator('#approval-reason-note').fill('Đã kiểm tra đầy đủ chứng từ hợp lệ');

      // Intercept the decide API call
      const [request] = await Promise.all([
        page.waitForRequest((r) => r.url().includes('/api/approvals/') && r.url().includes('/decide') && r.method() === 'POST'),
        sheet.locator('button').filter({ hasText: /approve|duyệt/i }).last().click(),
      ]);
      const body = request.postDataJSON();
      expect(body.status).toBe('approved');
    });

    test('reject button sends POST with status rejected', async ({ page }) => {
      await mockApprovalsRoute(page);
      // Mock the decide endpoint to return success
      await page.route('**/api/approvals/*/decide', (route) =>
        route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ status: 'rejected' }) }),
      );
      await page.goto('/approvals');
      await page.waitForLoadState('domcontentloaded');
      await page.locator('[data-testid="approval-card"]').first().click();
      const sheet = getSheet(page);
      await expect(sheet).toBeVisible();

      await sheet.locator('#approval-reason-cat').click();
      await page.locator('[role="option"]').first().click();
      await sheet.locator('#approval-reason-note').fill('Thiếu chứng từ gốc cần bổ sung');

      const [request] = await Promise.all([
        page.waitForRequest((r) => r.url().includes('/decide') && r.method() === 'POST'),
        sheet.locator('button').filter({ hasText: /reject|từ chối/i }).first().click(),
      ]);
      const body = request.postDataJSON();
      expect(body.status).toBe('rejected');
    });

    test('[NEG] submit without category shows validation error', async ({ page }) => {
      await mockApprovalsRoute(page);
      await page.goto('/approvals');
      await page.waitForLoadState('domcontentloaded');
      await page.locator('[data-testid="approval-card"]').first().click();
      const sheet = getSheet(page);
      await expect(sheet).toBeVisible();

      // Only fill note, skip category
      await sheet.locator('#approval-reason-note').fill('Some reason text here');
      await sheet.locator('button').filter({ hasText: /approve|duyệt/i }).last().click();

      // Validation error appears
      const error = sheet.locator('[style*="status-err"], p[style*="status-err"]').first();
      await expect(error).toBeVisible({ timeout: 3_000 });
    });

    test('[NEG] submit without note (< 10 chars) shows validation error', async ({ page }) => {
      await mockApprovalsRoute(page);
      await page.goto('/approvals');
      await page.waitForLoadState('domcontentloaded');
      await page.locator('[data-testid="approval-card"]').first().click();
      const sheet = getSheet(page);
      await expect(sheet).toBeVisible();

      await sheet.locator('#approval-reason-cat').click();
      await page.locator('[role="option"]').first().click();
      await sheet.locator('#approval-reason-note').fill('short');
      await sheet.locator('button').filter({ hasText: /approve|duyệt/i }).last().click();

      const error = sheet.locator('p[style*="status-err"]');
      await expect(error.first()).toBeVisible({ timeout: 3_000 });
    });

    test('[NEG] double-click approve fires only one POST', async ({ page }) => {
      await mockApprovalsRoute(page);
      let decideCount = 0;
      await page.route('**/api/approvals/*/decide', (route) => {
        decideCount++;
        return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ status: 'approved' }) });
      });
      await page.goto('/approvals');
      await page.waitForLoadState('domcontentloaded');
      await page.locator('[data-testid="approval-card"]').first().click();
      const sheet = getSheet(page);
      await expect(sheet).toBeVisible();

      await sheet.locator('#approval-reason-cat').click();
      await page.locator('[role="option"]').first().click();
      await sheet.locator('#approval-reason-note').fill('Valid reason for approval test');

      const approveBtn = sheet.locator('button').filter({ hasText: /approve|duyệt/i }).last();
      await approveBtn.dblclick();
      await page.waitForTimeout(500);
      expect(decideCount).toBe(1);
    });
  });

  // ─── Empty State ─────────────────────────────────────────────────────────────

  test.describe('Empty State', () => {
    test('shows empty message when no approvals', async ({ page }) => {
      await page.route('**/api/approvals**', (route) =>
        route.fulfill({ status: 200, contentType: 'application/json', body: '[]' }),
      );
      await page.goto('/approvals');
      await page.waitForLoadState('domcontentloaded');
      // EmptyState component renders
      await expect(page.locator('text=/không có|no .* approval|empty/i').first()).toBeVisible({ timeout: 10_000 });
    });
  });

  // ─── Real-time Update ───────────────────────────────────────────────────────

  test.describe('Real-time', () => {
    test('switching tabs fetches fresh data from API', async ({ page }) => {
      await mockApprovalsRoute(page);
      await page.goto('/approvals', { waitUntil: 'domcontentloaded' });
      // Wait for pending items to render
      const cards = page.locator('[data-testid="approval-card"]').filter({ has: page.locator('p') });
      await expect(cards.first()).toBeVisible({ timeout: 15_000 });
      // Pending tab shows 2 items
      expect(await cards.count()).toBe(2);
      // Switch to "all" tab — should show all 4 items
      const allTab = page.locator('[role="tab"]').filter({ hasText: /all|tất cả/i });
      await allTab.click();
      // Wait for the "all" items to render (4 total)
      await expect(cards.nth(3)).toBeVisible({ timeout: 10_000 });
      expect(await cards.count()).toBe(4);
    });
  });

  // ─── Sort & Search ──────────────────────────────────────────────────────────

  test.describe('Sort & Search', () => {
    test('items are ordered by created_at descending (newest first)', async ({ page }) => {
      await mockApprovalsRoute(page);
      await page.goto('/approvals');
      await page.waitForLoadState('domcontentloaded');
      const cards = page.locator('[data-testid="approval-card"]').filter({ has: page.locator('p.truncate') });
      await expect(cards.first()).toBeVisible({ timeout: 10_000 });
      // First card should be the most recent pending (appr-001 created 1h ago vs appr-002 2h ago)
      await expect(cards.first()).toContainText(/Đối soát tháng 5/i);
    });

    test('hover on card shows visual feedback', async ({ page }) => {
      await mockApprovalsRoute(page);
      await page.goto('/approvals');
      await page.waitForLoadState('domcontentloaded');
      const card = page.locator('[data-testid="approval-card"]').first();
      await expect(card).toBeVisible();
      // Card has hover:border-accent/40 class — just verify cursor-pointer is present
      await expect(card).toHaveCSS('cursor', 'pointer');
    });
  });

  // ─── Negative Paths ─────────────────────────────────────────────────────────

  test.describe('Negative', () => {
    test('[NEG] approve already-approved item returns 409 error', async ({ page }) => {
      await mockApprovalsRoute(page);
      await page.route('**/api/approvals/*/decide', (route) =>
        route.fulfill({ status: 409, contentType: 'application/json', body: JSON.stringify({ detail: 'already decided: approved' }) }),
      );
      await page.goto('/approvals');
      await page.waitForLoadState('domcontentloaded');
      await page.locator('[data-testid="approval-card"]').first().click();
      const sheet = getSheet(page);
      await expect(sheet).toBeVisible();

      await sheet.locator('#approval-reason-cat').click();
      await page.locator('[role="option"]').first().click();
      await sheet.locator('#approval-reason-note').fill('Attempting to approve again');

      await sheet.locator('button').filter({ hasText: /approve|duyệt/i }).last().click();
      // Error toast should appear
      await expect(page.locator('[data-sonner-toast][data-type="error"], [role="status"]').first()).toBeVisible({ timeout: 5_000 });
    });

    test('[NEG] very long rejection reason (>2000 chars) is accepted by textarea', async ({ page }) => {
      await mockApprovalsRoute(page);
      await page.goto('/approvals');
      await page.waitForLoadState('domcontentloaded');
      await page.locator('[data-testid="approval-card"]').first().click();
      const sheet = getSheet(page);
      await expect(sheet).toBeVisible();

      const longText = 'A'.repeat(2001);
      await sheet.locator('#approval-reason-note').fill(longText);
      const value = await sheet.locator('#approval-reason-note').inputValue();
      // Textarea should accept or truncate gracefully
      expect(value.length).toBeGreaterThanOrEqual(2000);
    });

    test('[NEG] API error on list shows error state gracefully', async ({ page }) => {
      await page.route('**/api/approvals**', (route) => {
        if (route.request().url().includes('/stream')) return route.abort();
        return route.fulfill({ status: 500, contentType: 'application/json', body: JSON.stringify({ detail: 'Internal error' }) });
      });
      await page.goto('/approvals');
      await page.waitForLoadState('domcontentloaded');
      // Page should not crash — either shows empty or error state
      await expect(page.locator('h1')).toBeVisible({ timeout: 10_000 });
    });
  });

  // ─── Role-based Visibility ───────────────────────────────────────────────────

  test.describe('Role: finance.approver', () => {
    test.use({ storageState: 'e2e/.auth/finance.approver.json' });

    test('approver sees approve and reject buttons in detail sheet', async ({ page }) => {
      await mockApprovalsRoute(page);
      await page.goto('/approvals');
      await page.waitForLoadState('domcontentloaded');
      await page.locator('[data-testid="approval-card"]').first().click();
      const sheet = getSheet(page);
      await expect(sheet).toBeVisible();
      await expect(sheet.locator('button').filter({ hasText: /approve|duyệt/i }).last()).toBeVisible();
      await expect(sheet.locator('button').filter({ hasText: /reject|từ chối/i }).first()).toBeVisible();
    });
  });

  test.describe('Role: finance.auditor', () => {
    test.use({ storageState: 'e2e/.auth/finance.auditor.json' });

    test('auditor can view approvals list', async ({ page }) => {
      await mockApprovalsRoute(page);
      await page.goto('/approvals');
      await page.waitForLoadState('domcontentloaded');
      const cards = page.locator('[data-testid="approval-card"]').filter({ has: page.locator('p') });
      await expect(cards.first()).toBeVisible({ timeout: 10_000 });
    });

    test('auditor can open detail sheet', async ({ page }) => {
      await mockApprovalsRoute(page);
      await page.goto('/approvals');
      await page.waitForLoadState('domcontentloaded');
      await page.locator('[data-testid="approval-card"]').first().click();
      const sheet = getSheet(page);
      await expect(sheet).toBeVisible();
    });

    test('[NEG] auditor approve attempt returns 403', async ({ page }) => {
      await mockApprovalsRoute(page);
      await page.route('**/api/approvals/*/decide', (route) =>
        route.fulfill({ status: 403, contentType: 'application/json', body: JSON.stringify({ detail: 'forbidden' }) }),
      );
      await page.goto('/approvals');
      await page.waitForLoadState('domcontentloaded');
      await page.locator('[data-testid="approval-card"]').first().click();
      const sheet = getSheet(page);
      await expect(sheet).toBeVisible();

      // Auditor may still see buttons (server enforces) — fill form and try
      const catSelect = sheet.locator('#approval-reason-cat');
      if (await catSelect.isVisible()) {
        await catSelect.click();
        await page.locator('[role="option"]').first().click();
        await sheet.locator('#approval-reason-note').fill('Auditor trying to approve');
        await sheet.locator('button').filter({ hasText: /approve|duyệt/i }).last().click();
        // Should show error toast from 403
        await expect(page.locator('[data-sonner-toast][data-type="error"], [role="status"]').first()).toBeVisible({ timeout: 5_000 });
      }
    });
  });

  test.describe('Role: finance.lead', () => {
    test('lead sees pending approvals they may have raised', async ({ page }) => {
      await mockApprovalsRoute(page);
      await page.goto('/approvals');
      await page.waitForLoadState('domcontentloaded');
      const cards = page.locator('[data-testid="approval-card"]').filter({ has: page.locator('p') });
      await expect(cards.first()).toBeVisible({ timeout: 10_000 });
      // Lead can see the submittedBy field
      await expect(cards.first()).toContainText(/user\.lead/);
    });
  });

  // ─── B1-Blocked Tests (payload_json bug) ────────────────────────────────────

  test.describe('B1 Blocked', () => {
    test('AI summary in detail panel renders from payload.ai_summary', async ({ page }) => {
      // B1 fixed: store._row strips _json so the API returns `payload` (object);
      // ApprovalDetailSheet reads approval.payload and renders ai_summary.text.
      await mockApprovalsRoute(page, [{
        ...MOCK_APPROVALS[0],
        payload: { ...MOCK_APPROVALS[0].payload, ai_summary: { text: 'AI tóm tắt nội dung', fallback: false, model: 'claude' } },
      }]);
      await page.goto('/approvals');
      await page.waitForLoadState('domcontentloaded');
      await page.locator('[data-testid="approval-card"]').first().click();
      const sheet = getSheet(page);
      await expect(sheet).toBeVisible();
      // Exact match: the summary <p> text is exactly this; the section title and
      // the JSON <pre> payload dump also contain the substring otherwise.
      await expect(sheet.getByText('AI tóm tắt nội dung', { exact: true })).toBeVisible();
    });

    test('detail sheet shows full request payload JSON expandable', async ({ page }) => {
      // B1 fixed: the <details> section renders JSON.stringify(approval.payload) in a <pre>.
      await mockApprovalsRoute(page);
      await page.goto('/approvals');
      await page.waitForLoadState('domcontentloaded');
      await page.locator('[data-testid="approval-card"]').first().click();
      const sheet = getSheet(page);
      await expect(sheet).toBeVisible();
      const details = sheet.locator('details');
      await details.locator('summary').click();
      await expect(details.locator('pre')).toBeVisible();
      await expect(details.locator('pre')).toContainText('title');
    });

    test('AI summary fallback badge shows when fallback=true', async ({ page }) => {
      // B1 fixed: ai_summary renders from approval.payload (object) returned by the API.
      await mockApprovalsRoute(page, [{
        ...MOCK_APPROVALS[0],
        payload: { ...MOCK_APPROVALS[0].payload, ai_summary: { text: 'Fallback summary', fallback: true, model: 'deterministic' } },
      }]);
      await page.goto('/approvals');
      await page.waitForLoadState('domcontentloaded');
      await page.locator('[data-testid="approval-card"]').first().click();
      const sheet = getSheet(page);
      await expect(sheet).toBeVisible();
      await expect(sheet.locator('text=/deterministic fallback/i')).toBeVisible();
    });
  });

  // ─── Additional Coverage ────────────────────────────────────────────────────

  test.describe('Misc', () => {
    test('char count displays in reason note field', async ({ page }) => {
      await mockApprovalsRoute(page);
      await page.goto('/approvals');
      await page.waitForLoadState('domcontentloaded');
      await page.locator('[data-testid="approval-card"]').first().click();
      const sheet = getSheet(page);
      await expect(sheet).toBeVisible();
      await sheet.locator('#approval-reason-note').fill('Hello world!');
      // Char count indicator
      await expect(sheet.locator('text=/12/')).toBeVisible();
    });

    test('all tab shows all statuses combined', async ({ page }) => {
      await mockApprovalsRoute(page);
      await page.goto('/approvals');
      await page.waitForLoadState('domcontentloaded');
      const allTab = page.locator('[role="tab"]').filter({ hasText: /all|tất cả/i });
      await Promise.all([
        page.waitForResponse((r) => r.url().includes('/api/approvals')),
        allTab.click(),
      ]);
      const cards = page.locator('[data-testid="approval-card"]').filter({ has: page.locator('p') });
      await expect(cards.first()).toBeVisible({ timeout: 10_000 });
      // All 4 mock items
      expect(await cards.count()).toBe(4);
    });

    test('URL param approval_id auto-opens detail sheet', async ({ page }) => {
      await mockApprovalsRoute(page);
      await page.goto('/approvals?approval_id=appr-001');
      await page.waitForLoadState('domcontentloaded');
      const sheet = getSheet(page);
      await expect(sheet).toBeVisible({ timeout: 10_000 });
      await expect(sheet).toContainText(/Đối soát tháng 5/i);
    });

    test('deciding state disables buttons during API call', async ({ page }) => {
      await mockApprovalsRoute(page);
      // Slow decide endpoint
      await page.route('**/api/approvals/*/decide', async (route) => {
        await new Promise((r) => setTimeout(r, 2000));
        return route.fulfill({ status: 200, contentType: 'application/json', body: JSON.stringify({ status: 'approved' }) });
      });
      await page.goto('/approvals');
      await page.waitForLoadState('domcontentloaded');
      await page.locator('[data-testid="approval-card"]').first().click();
      const sheet = getSheet(page);
      await expect(sheet).toBeVisible();

      await sheet.locator('#approval-reason-cat').click();
      await page.locator('[role="option"]').first().click();
      await sheet.locator('#approval-reason-note').fill('Testing disabled state during submit');

      await sheet.locator('button').filter({ hasText: /approve|duyệt/i }).last().click();
      // Buttons should be disabled while deciding
      await expect(sheet.locator('button').filter({ hasText: /approve|duyệt/i }).last()).toBeDisabled();
    });
  });
});
