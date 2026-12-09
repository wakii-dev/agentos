/**
 * Trang Dạy việc — bố cục 4 bước (spec ui-ux-polish-wave-2 R-A1): nội dung bản nháp chỉ
 * mount ở bước đang mở, nên mọi chỗ tìm nội dung của một bước phải mở tab bước đó trước.
 */
import { expect, type Locator, type Page } from "@playwright/test";

export type TeachStepName = "Hiểu việc" | "Các bước" | "Chạy thử" | "Kích hoạt";

export const draftPanel = (page: Page): Locator => page.locator('section[aria-label="Bản nháp quy trình"]');
/** Thanh dưới của cột bản nháp: nút Chạy thử / Kích hoạt quy trình + dòng lý do khoá. */
export const stepActions = (page: Page): Locator => draftPanel(page).getByTestId("teach-step-actions");

/** Bấm tab bước (tab nằm trong tablist, khác nút cùng tên ở thanh dưới) rồi chờ nó được chọn. */
export async function openTeachStep(page: Page, name: TeachStepName): Promise<void> {
  const tab = draftPanel(page)
    .getByRole("tablist", { name: "Các bước dạy việc" })
    .getByRole("tab", { name, exact: true });
  await tab.click();
  await expect(tab).toHaveAttribute("aria-selected", "true");
}
