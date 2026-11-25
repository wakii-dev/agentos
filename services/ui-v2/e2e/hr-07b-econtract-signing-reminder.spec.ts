/**
 * HR-07b "Nhắc ký HĐLĐ trên eContract" qua Portal thật (spec hr-07b-econtract-signing-reminder
 * T-12; R-8 · R-13 · R-14 · R-15 · R-20 · R-23).
 *
 *   1. HR chủ phiên eContract đăng nhập qua SSO công ty (persona E2E_HR07B_SSO trong
 *      E2E_PASSWORD_FILE: idp + tenant long_chau) — danh sách eContract đọc theo người đăng nhập.
 *   2. Mở `/workflows/wf_hr_07b.long_chau` → "Chạy quy trình": Ngày chạy (DatePicker
 *      dd/mm/yyyy), Cách gửi = Gửi thử (`test`), Người nhận thử = E2E_HR07B_TO → "Chạy".
 *   3. Lượt chạy kết thúc "succeeded" (bước duyệt qua Tự duyệt — chính sách của tenant).
 *   4. Thẻ "Kết quả" có đủ 7 bảng (R-15); hai bảng "Lỗi gửi" rỗng.
 *   5. Biên nhận hai bước gửi: không bước nào "failed"; E2E_HR07B_EXPECT_SENT=1 ⇒ ít nhất một
 *      bước "sent" (tin đi bằng bot của bước — R-23).
 *
 * Người nhận thử phải là tài khoản mà bot của bước nhắn được (bot FLC.BanNhanSu: chỉ người dùng
 * FRT). Khoá chống trùng gồm người nhận: cùng ngày + cùng người nhận lần hai ⇒ "already_sent".
 *
 * Chạy: E2E_PASSWORD_FILE=… E2E_HR07B_SSO=sso.hr07b E2E_HR07B_TO=<email FRT> \
 *   E2E_HR07B_DATE=2026-11-04 PLAYWRIGHT_BASE_URL=https://ci-agentos.frt.vn \
 *   npx playwright test --project=hr-07b
 */
import { expect, test, type Browser, type Page } from "@playwright/test";
import { apiCall } from "./helpers/api";
import { runOf } from "./helpers/guideRun";
import { ssoAccount } from "./helpers/target";

const WORKFLOW = "wf_hr_07b.long_chau";
const SSO = process.env.E2E_HR07B_SSO?.trim() || "";
const TO = process.env.E2E_HR07B_TO?.trim() || "";
/** ISO yyyy-MM-dd; trống ⇒ để mặc định của form (hôm nay). */
const RUN_DATE = process.env.E2E_HR07B_DATE?.trim() || "";
const EXPECT_SENT = process.env.E2E_HR07B_EXPECT_SENT === "1";
/** `result_steps` của wf_hr_07b (R-15) — tiêu đề bảng trên trang lượt chạy. */
const TABLES = ["Đã nhắc lần 1", "Đã nhắc lần 2", "Quá hạn", "Lỗi dữ liệu", "Lỗi gửi lần 1",
  "Lỗi gửi lần 2", "Chờ xử lý của HR"];
const SENDS = ["s08a_gui_lan1", "s08b_gui_lan2"];
const BUSY = ["running", "queued", "pending"];
const SETTLE_MS = 600_000;
const POLL_MS = 3_000;

interface Receipt { status?: string; failed_rows?: unknown[]; recipients_count?: number }
interface RunBody { outputs?: Record<string, { notify_receipt?: Receipt; skipped?: boolean } & Receipt> }

async function ssoSession(browser: Browser, name: string): Promise<Page> {
  const acct = ssoAccount(name);
  if (!acct?.idp) throw new Error(`E2E_HR07B_SSO=${name}: không có persona SSO (idp) trong E2E_PASSWORD_FILE`);
  const page = await (await browser.newContext()).newPage();
  await page.goto(`/bff/auth/oidc/start?idp=${encodeURIComponent(acct.idp)}&next=/workflows`);
  await page.locator('input[name="LoginInput.UserNameOrEmailAddress"]').fill(acct.username);
  await page.locator('input[name="LoginInput.Password"]').fill(acct.password);
  await page.locator('input[name="LoginInput.Password"]').press("Enter");
  await expect(page).toHaveURL(/\/workflows/, { timeout: 60_000 });
  return page;
}

async function settle(page: Page, runId: string): Promise<string> {
  const deadline = Date.now() + SETTLE_MS;
  let status = (await runOf(page, runId)).status;
  while (BUSY.includes(status) && Date.now() + POLL_MS < deadline) {
    await page.waitForTimeout(POLL_MS);
    status = (await runOf(page, runId)).status;
  }
  expect(BUSY, `lượt chạy ${runId} vẫn "${status}" sau ${SETTLE_MS / 1000} s`).not.toContain(status);
  return status;
}

const display = (iso: string) => iso.split("-").reverse().join("/");

test.describe.serial("HR-07b — nhắc ký HĐLĐ qua Portal", () => {
  test("chạy gửi thử ⇒ succeeded, đủ 7 bảng, không tin lỗi gửi", async ({ browser }) => {
    test.skip(!SSO || !TO, "cần E2E_HR07B_SSO (HR chủ phiên eContract) và E2E_HR07B_TO (người nhận thử)");
    const page = await ssoSession(browser, SSO);
    await page.goto(`/workflows/${WORKFLOW}`);
    await page.getByRole("button", { name: "Chạy quy trình" }).click();

    const date = page.locator("#run-run_date");
    await expect(date).toBeVisible({ timeout: 60_000 });
    if (RUN_DATE) {
      await date.fill(display(RUN_DATE));
      await date.press("Tab");
      await expect(date).toHaveValue(display(RUN_DATE));
    }
    await page.locator("#run-send_mode").selectOption("test");
    await page.locator("#run-test_recipient").fill(TO);
    await page.evaluate(() => window.scrollTo(0, document.scrollingElement?.scrollHeight ?? 0));
    await page.getByRole("button", { name: "Chạy", exact: true }).click();
    await expect(page).toHaveURL(/\/runs\/[^/]+$/, { timeout: 60_000 });
    const runId = new URL(page.url()).pathname.split("/runs/")[1];

    const status = await settle(page, runId);
    console.log(`[hr-07b] run=${runId} status=${status}`);
    expect(status).toBe("succeeded");

    await page.goto(`/runs/${runId}`);
    for (const title of TABLES) {
      const region = page.getByRole("region", { name: title, exact: true });
      const heading = page.getByRole("heading", { level: 3, name: title, exact: true });
      await expect(region.or(heading).first(), `bảng ${title}`).toBeVisible({ timeout: 60_000 });
    }
    for (const title of ["Lỗi gửi lần 1", "Lỗi gửi lần 2"]) {
      const heading = page.getByRole("heading", { level: 3, name: title, exact: true });
      // rỗng: 0 dòng, hoặc bước không chạy vì ngày đó không có hồ sơ ở mốc này (guard của bước gửi)
      await expect(heading.locator("xpath=following-sibling::*[1]"), `bảng ${title} rỗng`)
        .toHaveText(/^(Bảng không có dòng nào\.|Bước này chưa chạy trong lượt chạy này\.)$/);
    }

    const run = await apiCall<RunBody>(page, `/runs/${runId}`);
    expect(run.status, run.text).toBe(200);
    const statuses = SENDS.map((sid) => {
      const out = run.body?.outputs?.[sid];
      const receipt = out?.notify_receipt ?? out;
      console.log(`[hr-07b] ${sid}: ${out?.skipped ? "skipped" : receipt?.status} `
        + `(${receipt?.recipients_count ?? 0} tin)`);
      expect(receipt?.failed_rows ?? [], `${sid} có dòng lỗi gửi`).toEqual([]);
      return out?.skipped ? "skipped" : String(receipt?.status ?? "");
    });
    expect(statuses, "bước gửi lỗi").not.toContain("failed");
    if (EXPECT_SENT) expect(statuses, "không bước nào gửi được tin").toContain("sent");
  });
});
