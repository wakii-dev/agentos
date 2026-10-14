import { test, expect, type Page } from '@playwright/test';

// Visual verification of the structured-intake "Cổng vào" on the live kind cluster
// (fptshop has intake.structured ON). Drives /teams/new → analyze → the IntakePanel
// (assessment + readiness) → the OpChainEditor, capturing screenshots.

const REQ = [
  'Quy trình đối soát hóa đơn điện tử bán ra hàng tháng giữa Cơ quan Thuế (CQT) và',
  'báo cáo bán hàng nội bộ (BI FPTShop).',
  'Đầu vào: (1) Cổng BI FPTShop — đăng nhập, lọc theo ngày, xuất CSV;',
  '(2) Bảng kê hóa đơn bán ra trên cổng Thuế hoadondientu.gdt.gov.vn — xuất Excel.',
  'Xử lý: gộp 2 nguồn theo Số hóa đơn + Ký hiệu, group theo ngày/số HĐ tính tổng tiền + VAT,',
  'đối soát phát hiện dòng lệch giữa BI và Thuế. Đầu ra: file Excel danh sách chênh lệch.',
  'Chạy thủ công hàng tháng.',
].join(' ');

async function gotoTeamsNew(page: Page) {
  await page.goto('/teams/new');
  // teams-unified-flow (R-01/R-11): no entry-mode chooser — the unified step-1 form
  // renders immediately. The chat assistant auto-opens once on a fresh session; close
  // its drawer (it makes the background inert) before driving the form. Tolerant.
  const closeAssistant = page.getByRole('button', { name: /Đóng trợ lý/i });
  if (await closeAssistant.isVisible({ timeout: 4_000 }).catch(() => false)) {
    await closeAssistant.click().catch(() => {});
  }
  await expect(page.getByTestId('tc-team-name')).toBeVisible({ timeout: 15_000 });
}

test('Cổng vào — IntakePanel renders on the live cluster', async ({ page }) => {
  test.setTimeout(360_000); // analyze + the /intake LLM extraction can each take minutes
  await gotoTeamsNew(page);

  await page.getByTestId('tc-team-name').fill('E2E Cổng vào đối soát');
  // The requirement description (a file upload OR a description unblocks analyze).
  await page.locator('textarea').first().fill(REQ);
  await page.getByTestId('tc-analyze').click();

  // Analysis (old analyzer) completes → its result card renders.
  await expect(page.getByTestId('confidence-badge')).toBeVisible({ timeout: 240_000 });
  await page.screenshot({ path: '/tmp/intake-1-analysis.png', fullPage: true });

  // Re-enter via the ?session= anchor (the authoritative resume path) so the whole
  // draft + the structured-intake flag hydrate from teamGet, mounting the Cổng vào.
  const sessionId = new URL(page.url()).searchParams.get('session');
  expect(sessionId, 'analyze should anchor a ?session= id').toBeTruthy();
  await page.goto(`/teams/new?session=${sessionId}`);

  // The NEW structured-intake panel mounts after the analysis card (fptshop flag ON).
  const panel = page.getByTestId('intake-panel');
  await expect(panel).toBeVisible({ timeout: 120_000 });
  // The assessment populates from the /intake LLM extraction (mapped primitives or the
  // unmapped map-or-refuse list) — best-effort wait, then capture (the panel mounting
  // above is the hard assertion; the extraction latency is not).
  await page.locator('[data-testid^="intake-mapped-"],[data-testid^="intake-unmapped-"]')
    .first().waitFor({ state: 'visible', timeout: 180_000 }).catch(() => {});
  await page.getByTestId('intake-panel').scrollIntoViewIfNeeded().catch(() => {});
  await page.screenshot({ path: '/tmp/intake-2-panel.png', fullPage: true });

  // Trigger a build → the readiness checklist surfaces the MISSING_OP_PARAM items
  // (the Phase-6 pickers fill them); the op-chain editor should be present.
  const build = page.getByTestId('intake-build');
  if (await build.isVisible({ timeout: 5_000 }).catch(() => false)) {
    await build.click();
    await page.waitForTimeout(4_000);
    await page.screenshot({ path: '/tmp/intake-3-after-build.png', fullPage: true });
  }
  const editor = page.getByTestId('op-chain-editor');
  const hasEditor = await editor.isVisible({ timeout: 5_000 }).catch(() => false);
  console.log('OP_CHAIN_EDITOR_VISIBLE=' + hasEditor);

  // Report what the panel actually rendered (proof, not just a screenshot).
  const mappedCount = await page.locator('[data-testid^="intake-mapped-"]').count();
  const unmappedCount = await page.locator('[data-testid^="intake-unmapped-"]').count();
  const readinessIssues = await page.locator('[data-testid^="intake-readiness-issue-"]').count();
  console.log(`INTAKE_RENDER mapped=${mappedCount} unmapped=${unmappedCount} readinessIssues=${readinessIssues}`);
  expect(mappedCount + unmappedCount).toBeGreaterThan(0);
});
