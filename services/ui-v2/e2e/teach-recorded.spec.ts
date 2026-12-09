/**
 * Dạy quy trình có bước ghi thao tác — nửa Portal (spec `docs/specs/teach-recorded-workflow-e2e.html`
 * T-11 · R-3 · R-5 · R-6 · R-12 · R-14), qua ingress THẬT.
 *
 * Driver `scripts/e2e/teach_recorded_e2e.py` gọi project này SAU khi đã dạy, ghi, chạy thử,
 * kích hoạt và chạy xong một lượt (máy là host giả lập của lane), truyền qua env thứ người
 * dùng phải thấy trên Portal:
 *
 * | env | nghĩa |
 * |---|---|
 * | `E2E_TR_USER` / `E2E_TR_PASSWORD` | người dạy (chủ phiên, chủ máy) |
 * | `E2E_TR_SESSION` | `ts_…` phiên Dạy việc |
 * | `E2E_TR_STEPS` | JSON `[số bước của bước lặp, số bước của bước đơn]` sau khi bỏ nhiễu |
 * | `E2E_TR_PARAMS` | JSON nhãn tham số của bước lặp (`["Từ ngày","Đến ngày",…]`) |
 * | `E2E_TR_WORKFLOW` / `E2E_TR_WORKFLOW_NAME` | quy trình đã kích hoạt |
 * | `E2E_TR_RUN` + `E2E_TR_COUNTS` | lượt chạy xong + JSON `{matched, mismatched, only_left, only_right}` |
 *
 * Không có env ⇒ bỏ qua (project không chạy độc lập: dữ liệu do driver dựng). Đăng nhập bằng
 * form `/login` thật như `mcp-write-confirm.spec.ts`.
 */
import { openTeachStep } from "./helpers/teach";
import { account } from "./helpers/target";
import { expect, test, type Page } from "@playwright/test";

const USER = process.env.E2E_TR_USER ?? "";
const PASSWORD = process.env.E2E_TR_PASSWORD ?? (USER ? account(USER).password : "");
const SESSION = process.env.E2E_TR_SESSION ?? "";
const STEPS = JSON.parse(process.env.E2E_TR_STEPS ?? "[]") as number[];
const PARAMS = JSON.parse(process.env.E2E_TR_PARAMS ?? "[]") as string[];
const WORKFLOW = process.env.E2E_TR_WORKFLOW ?? "";
const WORKFLOW_NAME = process.env.E2E_TR_WORKFLOW_NAME ?? "";
const RUN = process.env.E2E_TR_RUN ?? "";
const COUNTS = JSON.parse(process.env.E2E_TR_COUNTS ?? "{}") as Record<string, number>;
const COUNT_LABELS: Record<string, string> = {
  matched: "Khớp",
  mismatched: "Lệch",
  only_left: "Chỉ có ở nguồn thứ nhất",
  only_right: "Chỉ có ở nguồn thứ hai",
};

async function login(page: Page): Promise<void> {
  await page.goto("/login?method=password");
  await page.getByLabel("Tài khoản", { exact: true }).fill(USER);
  await page.getByLabel("Mật khẩu", { exact: true }).fill(PASSWORD);
  await page.getByRole("button", { name: "Đăng nhập", exact: true }).click();
  await expect(page).not.toHaveURL(/\/login/, { timeout: 30_000 });
}

test.describe("Dạy quy trình có bước ghi thao tác (Portal)", () => {
  test.skip(!USER || !SESSION, "chỉ chạy khi driver teach_recorded gọi (dữ liệu do lane dựng)");

  test("thẻ bước máy: danh sách bước, tham số có kiểu, chạy thử đạt", async ({ page }) => {
    await login(page);
    await page.goto(`/workflows/new/${SESSION}`);
    await openTeachStep(page, "Các bước"); // R-A1: thẻ bước máy chỉ ở tab ②
    const cards = page.getByTestId("device-step");
    await expect(cards).toHaveCount(2, { timeout: 60_000 });
    const loop = cards.filter({ hasText: "Chạy lặp theo danh sách" });
    const single = cards.filter({ hasNotText: "Chạy lặp theo danh sách" });
    await expect(loop).toHaveCount(1);
    await expect(loop).toContainText(`Đã ghi: ${STEPS[0]} bước`);
    await expect(single).toContainText(`Đã ghi: ${STEPS[1]} bước`);
    for (const card of [loop, single]) {
      const pass = card.getByTestId("device-test-pass");
      await expect(pass).toContainText("Chạy thử đạt", { timeout: 30_000 });
      await expect(pass.getByRole("table")).toBeVisible();
      await expect(pass.getByRole("row")).toHaveCount(6); // header + 5 dòng xem trước
    }
    await loop.getByText("Các bước đã ghi, tham số và kỳ vọng").click();
    const steps = loop.getByRole("region", { name: "Các bước đã ghi" });
    await expect(steps).toBeVisible();
    await expect(steps).toContainText("Chỉ đọc");
    await expect(steps).not.toContainText("bước có vẻ là nhiễu"); // đã bỏ hết nhiễu
    // Typed parameters (R-5): one row per parameter, its label leading the row name.
    for (const label of PARAMS) {
      const escaped = label.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
      await expect(loop.getByRole("listitem", { name: new RegExp(`^${escaped}`) })).toHaveCount(1);
    }
    await expect(loop.getByRole("textbox", { name: "Khoá" }).first()).toHaveValue("date_from");
  });

  test("quy trình đã kích hoạt + thẻ kết quả lượt chạy", async ({ page }) => {
    test.skip(!WORKFLOW || !RUN, "thiếu quy trình / lượt chạy");
    await login(page);
    await page.goto(`/workflows/${WORKFLOW}/detail`);
    await expect(page.getByText(WORKFLOW_NAME).first()).toBeVisible({ timeout: 30_000 });
    await page.goto(`/runs/${RUN}`);
    const summary = page.getByRole("heading", { name: "Tóm tắt kết quả" });
    await expect(summary).toBeVisible({ timeout: 30_000 });
    await page.goto(`/workflows/new/${SESSION}`);
    const card = page.getByTestId("teach-run-result").last();
    await expect(card).toBeVisible({ timeout: 30_000 });
    for (const [key, value] of Object.entries(COUNTS)) {
      const row = card.getByRole("row").filter({
        has: page.getByRole("rowheader", { name: COUNT_LABELS[key] ?? key, exact: true }),
      });
      await expect(row.getByRole("cell")).toHaveText(value.toLocaleString("vi-VN"));
    }
  });
});
