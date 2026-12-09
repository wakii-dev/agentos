/**
 * Dạy từng bước (spec teach-compose-v2 T-23/T-25 · R-26 · R-28) — vòng dạy v3 qua ingress THẬT.
 *
 * Driver k9 (`tl_driver.py`, lõi chạy golden `teach_compose_run` + học viên mô phỏng) dựng phiên
 * v3 tới bước "phác cả quy trình" rồi gọi project này theo từng pha (env `E2E_TL_PHASE`):
 *
 * | pha | việc |
 * |---|---|
 * | `teach`  | context 1: "Bắt đầu dạy từng bước" → "Chạy kiểm tra" bước đầu → bảng kiểm tra hiện |
 * | `resume` | context MỚI (đăng nhập lại): bảng kiểm tra còn nguyên; `E2E_TL_LOCK=1` ⇒ khoá bằng nút; context MỚI nữa: vẫn "Đã khoá" |
 * | `exam`   | sau khi học viên dạy xong: context MỚI, thẻ bài thi còn hiện, đúng kết quả, đúng bản hiện tại |
 *
 * Không có env ⇒ bỏ qua. Đăng nhập bằng form `/login` thật như `teach-recorded.spec.ts`.
 */
import { openTeachStep } from "./helpers/teach";
import { account } from "./helpers/target";
import { expect, test, type Browser, type Page } from "@playwright/test";

const USER = process.env.E2E_TL_USER ?? "";
const PASSWORD = process.env.E2E_TL_PASSWORD ?? (USER ? account(USER).password : "");
const SESSION = process.env.E2E_TL_SESSION ?? "";
const PHASE = process.env.E2E_TL_PHASE ?? "";
const LOCK = process.env.E2E_TL_LOCK === "1";
const EXAM = process.env.E2E_TL_EXAM ?? "";

async function login(page: Page): Promise<void> {
  await page.goto("/login?method=password");
  await page.getByLabel("Tài khoản", { exact: true }).fill(USER);
  await page.getByLabel("Mật khẩu", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Đăng nhập", exact: true }).click();
  await expect(page).not.toHaveURL(/\/login/, { timeout: 30_000 });
}

async function freshLesson(browser: Browser): Promise<Page> {
  const context = await browser.newContext(); // new cookies = a new browser, nothing carried over
  const page = await context.newPage();
  await login(page);
  await page.goto(`/workflows/new/${SESSION}`);
  // R-A1: khung dạy từng bước chỉ mount ở tab ② "Các bước".
  await openTeachStep(page, "Các bước");
  await expect(page.getByTestId("lesson-panel")).toBeVisible({ timeout: 60_000 });
  return page;
}

test.describe("Dạy từng bước (v3)", () => {
  test.skip(!USER || !SESSION || !PHASE, "chỉ chạy khi driver k9 gọi (phiên do driver dựng)");
  test.setTimeout(600_000);

  test("vòng dạy: bắt đầu, chạy kiểm tra bước đầu", async ({ browser }) => {
    test.skip(PHASE !== "teach");
    const page = await freshLesson(browser);
    const panel = page.getByTestId("lesson-panel");
    await expect(panel).toHaveAttribute("data-phase", "plan");
    await page.getByRole("button", { name: "Bắt đầu dạy từng bước" }).click();
    await expect(panel).toHaveAttribute("data-phase", "skills", { timeout: 120_000 });
    const card = page.getByTestId("skill-card");
    await expect(card).toBeVisible();
    await card.getByRole("button", { name: "Chạy kiểm tra", exact: true }).click();
    await expect(card.getByTestId("skill-test")).toBeVisible({ timeout: 300_000 });
  });

  test("dạy tiếp ở browser context mới", async ({ browser }) => {
    test.skip(PHASE !== "resume");
    const page = await freshLesson(browser);
    await expect(page.getByTestId("lesson-panel")).toHaveAttribute("data-phase", "skills");
    const card = page.getByTestId("skill-card");
    await expect(card.getByTestId("skill-test")).toBeVisible({ timeout: 60_000 });
    await expect(page.getByTestId("lesson-resume")).toContainText("Lưu lúc");
    if (LOCK) {
      // A lock moves the cursor on: the card shows the next skill, the process graph keeps A.
      const lockedA = (p: Page) => p.getByRole("button", { name: /^A · .* · Đã khoá$/ });
      await card.getByRole("button", { name: /khoá/ }).first().click();
      await expect(lockedA(page)).toBeVisible({ timeout: 120_000 });
      const cursor = await page.getByRole("navigation", { name: "Các bước của bài dạy" })
        .getByRole("button", { pressed: true }).textContent();
      const again = await freshLesson(browser);
      await expect(lockedA(again)).toBeVisible({ timeout: 60_000 });
      await expect(again.getByRole("navigation", { name: "Các bước của bài dạy" })
        .getByRole("button", { pressed: true })).toHaveText(cursor ?? "");
    }
  });

  test("bài thi còn hiện sau khi mở lại", async ({ browser }) => {
    test.skip(PHASE !== "exam" || !EXAM);
    const page = await freshLesson(browser);
    const result = page.getByTestId("exam-result");
    await expect(result).toBeVisible({ timeout: 60_000 });
    await expect(result).toHaveAttribute("data-exam-result", EXAM);
    await expect(result).toHaveAttribute("data-exam-current", "true");
    if (EXAM === "pass") await expect(page.getByTestId("lesson-panel")).toHaveAttribute("data-phase", "ready");
  });
});
