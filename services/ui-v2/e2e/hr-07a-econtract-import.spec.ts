/**
 * HR-07a "Chuẩn bị file import HĐLĐ lên eContract và PPX" qua Portal thật (spec
 * hr-07a-econtract-import-prep R-1 · R-10 · R-13 · R-19; AD-7) — nửa giao diện của lane `hr_07a`
 * (`scripts/e2e-local.sh`; nửa Cowork + so từng ô với golden là
 * `scripts/e2e/hr_07a_cowork_e2e.py`, chạy trước).
 *
 *   1. HR (E2E_HR07A_USER, mặc định hr.operator — OQ-T15) đăng nhập form `/login` thật.
 *   2. Mở `/workflows/wf_hr_07a.long_chau` → "Chạy quy trình": 6 ô tệp hiện "Đang dùng mẫu đã
 *      lưu" (mapping + 5 mẫu), chỉ ô "danh sách ký" cần chọn tệp.
 *   3. Chọn tệp danh sách ký synthetic → "Đã tải lên 1 tệp." → "Chạy" → trang lượt chạy.
 *   4. Lượt chạy kết thúc "succeeded"; thẻ "Kết quả" có bảng "Bị loại" 12 dòng, "Cảnh báo" 4
 *      (golden `h07a_batch_rules_and_rejections` của wf_hr_07a 1.9.0).
 *   5. Thẻ "Báo cáo" có đúng 5 nút "Tải hr07a-…"; mỗi file: `/artifacts/{id}/download-url` 200
 *      và bấm nút tải thật ⇒ trình duyệt nhận một file > 0 byte.
 *
 * Bytes tải về lấy qua sự kiện download của tab mà nút mở (`useFileDownload`), không qua
 * `page.request`: request phía Node không đi qua `--host-resolver-rules` nên không tới được
 * `s3.<host>` của link ký sẵn (xem `helpers/api.ts`). So từng ô với golden ở nửa Python (AD-7:
 * ui-v2 không có thư viện xlsx).
 *
 * Cần sẵn (T-9): pack hr-h5 1.6.0 (wf_hr_07a 1.9.0, form eContract V3) đã nạp ở long_chau, 6
 * tệp lưu sẵn đã lưu theo V3 (file quy đổi có sheet "Phân loại HĐ", 3 mẫu kí mới / tái kí V3 —
 * bản lưu cũ có sheet "HĐ" làm lượt chạy dừng), mock `lc-hr-profile` đang chạy (AD-27). Dữ liệu
 * chỉ là synthetic (R-17).
 *
 * Chạy: `bash scripts/e2e-local.sh --only hr_07a` (hoặc `npx playwright test --project=hr-07a`).
 */
import { expect, test } from "@playwright/test";
import { guideSession } from "./helpers/guideRun";
import { downloadedBytes, expectReports, expectResultTables, settle, ssoSession, submitRun } from "./helpers/hr07aRun";

/** Người chạy (OQ-T15: tài khoản HR của Long Châu trên dev EKS còn chờ) — MỘT chỗ. */
const HR = process.env.E2E_HR07A_USER ?? "hr.operator";
const WORKFLOW = "wf_hr_07a.long_chau";
/**
 * Chế độ dữ liệu thật (dev EKS gọi aegis thật — AGENTOS_MCP_AEGIS_BASE_URL có trên cluster, nên mã
 * NV giả bị Inside trả 404 và aegis chỉ nhận token đăng nhập qua SSO công ty):
 *   E2E_HR07A_SSO=<persona sso.* trong E2E_PASSWORD_FILE> — đăng nhập qua IdP của persona;
 *   E2E_HR07A_CONTRACT_LIST=<xlsx 9 cột, mã thật, ngoài repo>;
 *   E2E_HR07A_EXPECT='{"Bị loại":0,"Cảnh báo":0,"files":["hr07a-econtract-hd24t.xlsx", …]}'.
 * Không đặt ⇒ lô synthetic của golden (mock lc-hr-profile), như cũ.
 */
const SSO = process.env.E2E_HR07A_SSO?.trim() || "";
/** E2E_HR07A_SAMPLE=<tên file mẫu đã lưu cho contract_list> ⇒ bấm "Tải file mẫu" và kiểm tải được. */
const EXPECT_SAMPLE = process.env.E2E_HR07A_SAMPLE?.trim() || "";
const EXPECT = JSON.parse(process.env.E2E_HR07A_EXPECT || "null") as
  ({ files: string[] } & Record<string, number | string[]>) | null;
const CONTRACT_LIST = process.env.E2E_HR07A_CONTRACT_LIST?.trim() || new URL(
  "../../tests/fixtures/workflow_golden/files/hr07a-contract-list-synthetic.xlsx", import.meta.url,
).pathname;
/** Ô tệp có mẫu cố định: mapping HĐLĐ + 5 mẫu import. */
const STORED_INPUTS = 6;
/** Tiêu đề bảng kết quả (tên bước khai ở `result_steps`) → số dòng của lô synthetic (golden 1.9.0). */
const RESULT_ROWS: Record<string, number> = EXPECT
  ? { "Bị loại": Number(EXPECT["Bị loại"]), "Cảnh báo": Number(EXPECT["Cảnh báo"]) }
  : { "Bị loại": 12, "Cảnh báo": 4 };
/** Nhãn cột của từng bảng (`result_steps[].labels`, theo thứ tự `columns`) — R-10 "đúng cột". */
const RESULT_HEADERS: Record<string, string[]> = {
  "Bị loại": ["Mã NV", "Tên NV", "Mã mẫu", "Lý do"],
  "Cảnh báo": ["Mã NV", "Tên NV", "Cảnh báo"],
};
const OUTPUTS = EXPECT?.files ?? [
  "hr07a-econtract-hdtv.xlsx",
  "hr07a-econtract-hd12t.xlsx",
  "hr07a-econtract-hd24t.xlsx",
  "hr07a-econtract-hd24t-plbn.xlsx",
  "hr07a-ppx-import.xlsx",
];
/**
 * Ngân sách chờ lượt chạy. Nhỏ hơn timeout của project `hr-07a` (900 s) đủ chỗ cho đăng nhập,
 * tải lên và 5 lần tải file (≤ 60 s mỗi lần) ⇒ chạy chậm báo bằng assertion rõ ràng, không bằng
 * timeout của test.
 */
const SETTLE_MS = 600_000;

test.describe.serial("HR-07a — file import eContract + PPX qua Portal", () => {
  test("chạy với 6 tệp lưu sẵn + danh sách ký ⇒ Bị loại 12, Cảnh báo 4, 5 file tải được", async ({ browser }) => {
    const page = SSO ? await ssoSession(browser, SSO, "E2E_HR07A_SSO") : await guideSession(browser, HR);
    await page.goto(`/workflows/${WORKFLOW}`);
    await page.getByRole("button", { name: "Chạy quy trình" }).click();
    await expect(page.getByText(/Đang dùng mẫu đã lưu/)).toHaveCount(STORED_INPUTS, { timeout: 60_000 });

    if (EXPECT_SAMPLE) {  // run-input-sample-file R-4: "Tải file mẫu" downloads the saved sample
      const sample = page.getByTestId("sample-download-contract_list");
      await expect(sample).toContainText(EXPECT_SAMPLE);
      const bytes = await downloadedBytes(page, sample.getByRole("button", { name: /Tải file mẫu/ }));
      console.log(`[hr-07a] file mẫu ${EXPECT_SAMPLE}: ${bytes} B`);
      expect(bytes).toBeGreaterThan(0);
    }

    const runId = await submitRun(page, "contract_list", CONTRACT_LIST);
    const status = await settle(page, runId, SETTLE_MS);
    console.log(`[hr-07a] run=${runId} status=${status}`);
    expect(status).toBe("succeeded");

    await page.goto(`/runs/${runId}`);
    await expectResultTables(page, RESULT_ROWS, RESULT_HEADERS);
    await expectReports(page, runId, "hr07a-", OUTPUTS, "hr-07a");
  });
});
