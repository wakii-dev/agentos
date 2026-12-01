/**
 * Shared steps of the two HR-07a Portal lanes (Long Châu `hr-07a`, FPT Shop `hr-07a-fptshop`):
 * company-SSO sign-in, run settle with a budget, real browser download, result tables + report
 * buttons + artifacts. One place, so the two specs cannot drift (rules G5 DRY).
 */
import { statSync } from "node:fs";
import { expect, type Browser, type Locator, type Page } from "@playwright/test";
import { apiCall } from "./api";
import { runOf } from "./guideRun";
import { ssoAccount } from "./target";

const BUSY = ["running", "queued", "pending"];
const POLL_MS = 3_000;

interface SummaryArtifact { artifact_id: number; name: string }

/**
 * Đăng nhập qua SSO công ty của persona `name` (idp + tài khoản trong E2E_PASSWORD_FILE): cửa
 * BFF `/bff/auth/oidc/start?idp=` rồi form của IdP (LoginInput.*). Token này là token aegis nhận
 * (token_strategy user, transport aegis ⇒ phải đăng nhập qua SSO công ty).
 */
export async function ssoSession(browser: Browser, name: string, envName: string): Promise<Page> {
  const acct = ssoAccount(name);
  if (!acct?.idp) throw new Error(`${envName}=${name}: không có persona SSO (idp) trong E2E_PASSWORD_FILE`);
  const page = await (await browser.newContext()).newPage();
  await page.goto(`/bff/auth/oidc/start?idp=${encodeURIComponent(acct.idp)}&next=/workflows`);
  await page.locator('input[name="LoginInput.UserNameOrEmailAddress"]').fill(acct.username);
  await page.locator('input[name="LoginInput.Password"]').fill(acct.password);
  await page.locator('input[name="LoginInput.Password"]').press("Enter");
  await expect(page).toHaveURL(/\/workflows/, { timeout: 60_000 });
  return page;
}

/** Chờ lượt chạy rời trạng thái đang chạy, dừng khi hết `settleMs`; còn chạy ⇒ assertion đỏ. */
export async function settle(page: Page, runId: string, settleMs: number): Promise<string> {
  const deadline = Date.now() + settleMs;
  let status = (await runOf(page, runId)).status;
  while (BUSY.includes(status) && Date.now() + POLL_MS < deadline) {
    await page.waitForTimeout(POLL_MS);
    status = (await runOf(page, runId)).status;
  }
  expect(BUSY, `lượt chạy ${runId} vẫn "${status}" sau ${settleMs / 1000} s`).not.toContain(status);
  return status;
}

/**
 * Bấm nút tải: nút mở một tab rồi trỏ tab tới link ký sẵn (`useFileDownload`) ⇒ trình duyệt tải
 * file. Trả số byte của file đã tải. Nghe "download" ngay khi tab mới xuất hiện (trước khi link
 * được gán — link chỉ có sau một lượt gọi API), nên không lỡ sự kiện.
 */
export async function downloadedBytes(page: Page, button: Locator): Promise<number> {
  const started = page.context().waitForEvent("page").then(async (tab) => ({
    tab, download: await tab.waitForEvent("download", { timeout: 60_000 }),
  }));
  await button.click();
  const { tab, download } = await started;
  try {
    return statSync(await download.path()).size;
  } finally {
    await tab.close().catch(() => undefined);
  }
}

/** Form chạy: chọn tệp danh sách ký, kiểm nút «Báo lỗi» không đè «Chạy», chạy ⇒ id lượt chạy. */
export async function submitRun(page: Page, inputId: string, file: string): Promise<string> {
  await page.locator(`#run-${inputId}`).setInputFiles(file);
  await expect(page.getByText("Đã tải lên 1 tệp.")).toBeVisible({ timeout: 60_000 });
  // Nút nổi «Báo lỗi» (fixed, góc phải dưới) không được đè nút «Chạy» khi cuộn tới cuối trang.
  await page.evaluate(() => window.scrollTo(0, document.scrollingElement?.scrollHeight ?? 0));
  const fab = page.getByRole("button", { name: /Báo lỗi & góp ý/ });
  if (await fab.isVisible().catch(() => false)) {
    const [run, bug] = [await page.getByRole("button", { name: "Chạy", exact: true }).boundingBox(),
      await fab.boundingBox()];
    const apart = !run || !bug || run.y + run.height <= bug.y || bug.y + bug.height <= run.y
      || run.x + run.width <= bug.x || bug.x + bug.width <= run.x;
    expect(apart, `nút «Chạy» ${JSON.stringify(run)} bị nút «Báo lỗi» ${JSON.stringify(bug)} đè`).toBe(true);
  }
  await page.getByRole("button", { name: "Chạy", exact: true }).click();
  await expect(page).toHaveURL(/\/runs\/[^/]+$/, { timeout: 60_000 });
  return new URL(page.url()).pathname.split("/runs/")[1];
}

/** Thẻ «Kết quả»: mỗi bảng đúng cột (nhãn `result_steps`) và đúng số dòng; 0 dòng ⇒ bảng rỗng. */
export async function expectResultTables(
  page: Page, rows: Record<string, number>, headers: Record<string, string[]>,
): Promise<void> {
  for (const [title, count] of Object.entries(rows)) {
    if (count === 0) {  // RunResultTables: a 0-row table is its heading + "Bảng không có dòng nào."
      const heading = page.getByRole("heading", { level: 3, name: title, exact: true });
      await expect(heading, `bảng ${title}`).toBeVisible({ timeout: 60_000 });
      await expect(heading.locator("xpath=following-sibling::*[1]"), `bảng ${title} rỗng`)
        .toHaveText("Bảng không có dòng nào.");
      continue;
    }
    const table = page.getByRole("region", { name: title, exact: true });
    await expect(table, `bảng ${title}`).toBeVisible({ timeout: 60_000 });
    await expect(table.locator("thead th"), `cột ${title}`).toHaveText(headers[title]);
    await expect(table.locator("tbody tr"), `số dòng ${title}`).toHaveCount(count);
  }
}

/**
 * Thẻ «Báo cáo»: đúng `outputs` nút «Tải …» (tiền tố `prefix`), artifact của lượt chạy trùng tên,
 * mỗi file có link ký sẵn và tải thật được > 0 byte.
 */
export async function expectReports(
  page: Page, runId: string, prefix: string, outputs: string[], tag: string,
): Promise<void> {
  const reports = page.getByRole("heading", { level: 2, name: "Báo cáo", exact: true }).locator("xpath=..");
  await expect(reports.getByRole("button", { name: new RegExp(`^Tải ${prefix}`) })).toHaveCount(outputs.length);
  for (const name of outputs) {
    await expect(reports.getByRole("button", { name: `Tải ${name}`, exact: true })).toHaveCount(1);
  }
  const summary = await apiCall<{ artifacts?: SummaryArtifact[] }>(page, `/runs/${runId}/summary`);
  expect(summary.status, summary.text).toBe(200);
  const artifacts = summary.body?.artifacts ?? [];
  expect(artifacts.map((a) => a.name).sort()).toEqual([...outputs].sort());
  for (const artifact of artifacts) {
    const link = await apiCall<{ url?: string }>(page, `/artifacts/${artifact.artifact_id}/download-url`);
    expect(link.status, `${artifact.name}: ${link.text}`).toBe(200);
    expect(link.body?.url ?? "", artifact.name).not.toBe("");
    const bytes = await downloadedBytes(page, reports.getByRole("button", { name: `Tải ${artifact.name}`, exact: true }));
    console.log(`[${tag}] ${artifact.name} ${bytes} byte`);
    expect(bytes, artifact.name).toBeGreaterThan(0);
  }
}
