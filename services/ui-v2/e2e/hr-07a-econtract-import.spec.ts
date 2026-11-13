/**
 * HR-07a "Chuẩn bị file import HĐLĐ lên eContract và PPX" qua Portal thật (spec
 * hr-07a-econtract-import-prep R-1 · R-10 · R-13; AD-7) — nửa giao diện của lane `hr_07a`
 * (`scripts/e2e-local.sh`; nửa Cowork + so từng ô với golden là
 * `scripts/e2e/hr_07a_cowork_e2e.py`, chạy trước).
 *
 *   1. HR (E2E_HR07A_USER, mặc định hr.operator — OQ-T15) đăng nhập form `/login` thật.
 *   2. Mở `/workflows/wf_hr_07a.long_chau` → "Chạy quy trình": 6 ô tệp hiện "Đang dùng mẫu đã
 *      lưu" (mapping + 5 mẫu), chỉ ô "danh sách ký" cần chọn tệp.
 *   3. Chọn tệp danh sách ký synthetic → "Đã tải lên 1 tệp." → "Chạy" → trang lượt chạy.
 *   4. Lượt chạy kết thúc "succeeded"; thẻ "Kết quả" có bảng "Bị loại" 13 dòng, "Cảnh báo" 3.
 *   5. Thẻ "Báo cáo" có đúng 5 nút "Tải hr07a-…"; mỗi file: `/artifacts/{id}/download-url` 200
 *      và bấm nút tải thật ⇒ trình duyệt nhận một file > 0 byte.
 *
 * Bytes tải về lấy qua sự kiện download của tab mà nút mở (`useFileDownload`), không qua
 * `page.request`: request phía Node không đi qua `--host-resolver-rules` nên không tới được
 * `s3.<host>` của link ký sẵn (xem `helpers/api.ts`). So từng ô với golden ở nửa Python (AD-7:
 * ui-v2 không có thư viện xlsx).
 *
 * Cần sẵn (T-9): pack hr-h5 1.2.0 đã nạp ở long_chau, 6 tệp lưu sẵn đã lưu (AD-12), mock
 * `lc-hr-profile` đang chạy (AD-27). Dữ liệu chỉ là synthetic (R-17).
 *
 * Chạy: `bash scripts/e2e-local.sh --only hr_07a` (hoặc `npx playwright test --project=hr-07a`).
 */
import { statSync } from "node:fs";
import { expect, test, type Locator, type Page } from "@playwright/test";
import { apiCall } from "./helpers/api";
import { guideSession, runOf } from "./helpers/guideRun";

/** Người chạy (OQ-T15: tài khoản HR của Long Châu trên dev EKS còn chờ) — MỘT chỗ. */
const HR = process.env.E2E_HR07A_USER ?? "hr.operator";
const WORKFLOW = "wf_hr_07a.long_chau";
const CONTRACT_LIST = new URL(
  "../../tests/fixtures/workflow_golden/files/hr07a-contract-list-synthetic.xlsx", import.meta.url,
).pathname;
/** Ô tệp có mẫu cố định: mapping HĐLĐ + 5 mẫu import. */
const STORED_INPUTS = 6;
/** Tiêu đề bảng kết quả (tên bước khai ở `result_steps`) → số dòng của lô synthetic. */
const RESULT_ROWS: Record<string, number> = { "Bị loại": 13, "Cảnh báo": 3 };
/** Nhãn cột của từng bảng (`result_steps[].labels`, theo thứ tự `columns`) — R-10 "đúng cột". */
const RESULT_HEADERS: Record<string, string[]> = {
  "Bị loại": ["Mã NV", "Tên NV", "Mã mẫu", "Lý do"],
  "Cảnh báo": ["Mã NV", "Tên NV", "Cảnh báo"],
};
const OUTPUTS = [
  "hr07a-econtract-hdtv.xlsx",
  "hr07a-econtract-hd12t.xlsx",
  "hr07a-econtract-hd24t.xlsx",
  "hr07a-econtract-hd24t-plbn.xlsx",
  "hr07a-ppx-import.xlsx",
];
const BUSY = ["running", "queued", "pending"];

interface SummaryArtifact { artifact_id: number; name: string }

/**
 * Ngân sách chờ lượt chạy 37 bước. Nhỏ hơn timeout của project `hr-07a` (900 s) đủ chỗ cho
 * đăng nhập, tải lên và 5 lần tải file (≤ 60 s mỗi lần) ⇒ chạy chậm báo bằng assertion rõ ràng,
 * không bằng timeout của test.
 */
const SETTLE_MS = 600_000;
const POLL_MS = 3_000;

/** Chờ lượt chạy rời trạng thái đang chạy, dừng khi hết `SETTLE_MS`; còn chạy ⇒ assertion đỏ. */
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

/**
 * Bấm nút tải: nút mở một tab rồi trỏ tab tới link ký sẵn (`useFileDownload`) ⇒ trình duyệt tải
 * file. Trả số byte của file đã tải. Nghe "download" ngay khi tab mới xuất hiện (trước khi link
 * được gán — link chỉ có sau một lượt gọi API), nên không lỡ sự kiện.
 */
async function downloadedBytes(page: Page, button: Locator): Promise<number> {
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

test.describe.serial("HR-07a — file import eContract + PPX qua Portal", () => {
  test("chạy với 6 tệp lưu sẵn + danh sách ký ⇒ Bị loại 13, Cảnh báo 3, 5 file tải được", async ({ browser }) => {
    const page = await guideSession(browser, HR);
    await page.goto(`/workflows/${WORKFLOW}`);
    await page.getByRole("button", { name: "Chạy quy trình" }).click();
    await expect(page.getByText(/Đang dùng mẫu đã lưu/)).toHaveCount(STORED_INPUTS, { timeout: 60_000 });

    await page.locator("#run-contract_list").setInputFiles(CONTRACT_LIST);
    await expect(page.getByText("Đã tải lên 1 tệp.")).toBeVisible({ timeout: 60_000 });
    await page.getByRole("button", { name: "Chạy", exact: true }).click();
    await expect(page).toHaveURL(/\/runs\/[^/]+$/, { timeout: 60_000 });
    const runId = new URL(page.url()).pathname.split("/runs/")[1];

    const status = await settle(page, runId);
    console.log(`[hr-07a] run=${runId} status=${status}`);
    expect(status).toBe("succeeded");

    await page.goto(`/runs/${runId}`);
    for (const [title, rows] of Object.entries(RESULT_ROWS)) {
      const table = page.getByRole("region", { name: title, exact: true });
      await expect(table, `bảng ${title}`).toBeVisible({ timeout: 60_000 });
      await expect(table.locator("thead th"), `cột ${title}`).toHaveText(RESULT_HEADERS[title]);
      await expect(table.locator("tbody tr"), `số dòng ${title}`).toHaveCount(rows);
    }

    const reports = page.getByRole("heading", { level: 2, name: "Báo cáo", exact: true }).locator("xpath=..");
    await expect(reports.getByRole("button", { name: /^Tải hr07a-/ })).toHaveCount(OUTPUTS.length);
    for (const name of OUTPUTS) {
      await expect(reports.getByRole("button", { name: `Tải ${name}`, exact: true })).toHaveCount(1);
    }

    const summary = await apiCall<{ artifacts?: SummaryArtifact[] }>(page, `/runs/${runId}/summary`);
    expect(summary.status, summary.text).toBe(200);
    const artifacts = summary.body?.artifacts ?? [];
    expect(artifacts.map((a) => a.name).sort()).toEqual([...OUTPUTS].sort());
    for (const artifact of artifacts) {
      const link = await apiCall<{ url?: string }>(page, `/artifacts/${artifact.artifact_id}/download-url`);
      expect(link.status, `${artifact.name}: ${link.text}`).toBe(200);
      expect(link.body?.url ?? "", artifact.name).not.toBe("");
      const bytes = await downloadedBytes(page, reports.getByRole("button", { name: `Tải ${artifact.name}`, exact: true }));
      console.log(`[hr-07a] ${artifact.name} ${bytes} byte`);
      expect(bytes, artifact.name).toBeGreaterThan(0);
    }
  });
});
