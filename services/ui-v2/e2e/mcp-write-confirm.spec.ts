/**
 * Xác nhận gửi biểu mẫu trên máy — Portal qua ingress THẬT (spec
 * `docs/specs/mcp-enablement.html` R-13 · T-15). Nửa trình duyệt của lane `mcp_onboarding`:
 * driver `scripts/e2e/mcp_onboarding_e2e.py` gọi project này ĐÚNG lúc máy (host giả lập áp
 * trần pack) đang DỪNG trước nút gửi, truyền qua env điều người dùng phải thấy.
 *
 * | `E2E_WC_ACTION` | Việc |
 * |---|---|
 * | `confirm` | trang Phiếu duyệt: khu "Xác nhận gửi biểu mẫu trên máy" hiện đúng quy trình · bước · trang · mọi ô và giá trị; bấm "Xác nhận" (`E2E_WC_STANDING=1` ⇒ tick "Tự duyệt các lần sau") |
 * | `revoke`  | trang Thiết bị: khu "Tự duyệt gửi biểu mẫu" có dòng của bước đó; "Thu hồi" kèm lý do |
 *
 * Không có env ⇒ bỏ qua (project này không chạy độc lập: máy phải đang chờ). Đăng nhập
 * bằng form `/login` thật như `auth.setup.ts`, với CHỦ MÁY (`E2E_WC_USER`) — quyết định là
 * sự đồng ý của chính chủ máy, không phải người duyệt quy trình.
 */
import { account } from "./helpers/target";
import { expect, test, type Page } from "@playwright/test";

const ACTION = process.env.E2E_WC_ACTION ?? "";
const USER = process.env.E2E_WC_USER ?? "";
const PASSWORD = process.env.E2E_WC_PASSWORD ?? (USER ? account(USER).password : "");
/** `<tên quy trình> · <tên bước>` — tiêu đề thẻ (WriteConfirmationsSection / standingTitle). */
const TITLE = process.env.E2E_WC_TITLE ?? "";
const ORIGIN = process.env.E2E_WC_ORIGIN ?? "";
const FIELDS = JSON.parse(process.env.E2E_WC_FIELDS ?? "[]") as [string, string][];
const STANDING = process.env.E2E_WC_STANDING === "1";
const REASON = process.env.E2E_WC_REASON ?? "e2e-onb: thu hồi để kiểm hỏi lại";

async function login(page: Page): Promise<void> {
  await page.goto("/login?method=password");
  await page.getByLabel("Tài khoản", { exact: true }).fill(USER);
  await page.getByLabel("Mật khẩu", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Đăng nhập", exact: true }).click();
  await expect(page).not.toHaveURL(/\/login/, { timeout: 30_000 });
  await expect(page.getByRole("navigation", { name: "Điều hướng chính" })).toBeVisible();
}

test.describe("R-13 · xác nhận gửi biểu mẫu trên máy (Portal)", () => {
  test.skip(!ACTION || !USER || !TITLE, "chỉ chạy khi driver mcp_onboarding gọi (máy đang chờ)");

  test("Phiếu duyệt: thấy đủ tóm tắt rồi Xác nhận", async ({ page }) => {
    test.skip(ACTION !== "confirm", "action khác");
    await login(page);
    await page.goto("/approvals");
    const section = page.getByRole("region", { name: "Xác nhận gửi biểu mẫu trên máy" });
    await expect(section).toBeVisible();
    // The card is a <section aria-labelledby=heading> — one per pending ask.
    const card = section.getByRole("region", { name: TITLE, exact: true });
    await expect(card).toHaveCount(1, { timeout: 30_000 });
    await expect(card).toContainText(`Trang ${ORIGIN}`);
    for (const [label, value] of FIELDS) {
      const row = card.getByRole("row")
        .filter({ has: page.getByRole("rowheader", { name: label, exact: true }) });
      await expect(row).toHaveCount(1);
      await expect(row.getByRole("cell")).toHaveText(value);
    }
    await expect(card.getByRole("row")).toHaveCount(FIELDS.length + 1); // + header row
    const standing = card.getByLabel("Tự duyệt các lần sau cho quy trình này");
    await expect(standing).not.toBeChecked();
    if (STANDING) await standing.check();
    await card.getByRole("button", { name: `Xác nhận gửi biểu mẫu: ${TITLE}` }).click();
    await expect(section.getByRole("status")).toContainText(
      STANDING ? "Các lần sau của bước này sẽ tự duyệt" : "Đã xác nhận — máy đang gửi biểu mẫu.",
    );
  });

  test("Thiết bị: Thu hồi tự duyệt của bước", async ({ page }) => {
    test.skip(ACTION !== "revoke", "action khác");
    await login(page);
    await page.goto("/devices");
    const section = page.getByRole("region", { name: "Tự duyệt gửi biểu mẫu" });
    const revoke = section.getByRole("button", { name: `Thu hồi tự duyệt: ${TITLE}`, exact: true });
    await expect(revoke).toHaveCount(1, { timeout: 30_000 });
    await revoke.click();
    const dialog = page.getByRole("dialog", { name: `Thu hồi tự duyệt — ${TITLE}` });
    await dialog.getByLabel("Lý do thu hồi").fill(REASON);
    await dialog.getByRole("button", { name: "Thu hồi", exact: true }).click();
    await expect(dialog).toBeHidden();
    await expect(revoke).toHaveCount(0);
  });
});
