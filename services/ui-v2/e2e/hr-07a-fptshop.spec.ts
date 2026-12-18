/**
 * HR-07a FPT Shop "Chuẩn bị file import HĐLĐ lên eContract" qua Portal thật (spec hr-07-fptshop
 * R-1, R-5, R-10…R-14, T-9, T-20; AD-15…AD-18, AD-28) — lane Playwright `hr-07a-fptshop`.
 *
 *   1. HR (E2E_HR07A_FPTSHOP_USER, mặc định hr.operator — vai "HR — người chạy" của tenant fptshop
 *      trong docs/guide/digital-worker-team-test-guide.html) đăng nhập form `/login` thật.
 *   2. Mở `/workflows/wf_hr_07a_fptshop.fptshop` → "Chạy quy trình": 8 ô tệp hiện "Đang dùng mẫu
 *      đã lưu" (file quy đổi 4 sheet + 7 mẫu, 1.9.0: HĐTV - BO và HĐTV - FO), chỉ ô "danh sách ký" cần chọn tệp; 1.2.0 không còn
 *      ô nhập chữ nào (AD-17 bỏ người đẩy HĐ, AD-18 bỏ mã Inside người tạo).
 *   3. Chọn tệp danh sách ký → "Đã tải lên 1 tệp." → "Chạy" → trang lượt chạy.
 *   4. Lượt chạy kết thúc "succeeded"; thẻ "Kết quả" có bảng "Bị loại" 10 dòng, "Cảnh báo" 2
 *      (golden `h07af_batch_two_entities`).
 *   5. Thẻ "Báo cáo" có đúng 8 nút "Tải hr07a-fptshop-…" — một file mỗi form eContract (AD-15:
 *      `split_by` form, tên `hr07a-fptshop-<mẫu>-<form>.xlsx`); mỗi file có link ký sẵn và tải
 *      thật > 0 byte.
 *
 * Kỳ vọng mặc định (bước 4–5) là của lô synthetic trong golden: chỉ đúng khi 8 tệp lưu sẵn là bản
 * synthetic của fixture (`hr07a-fptshop-*-marked-template.xlsx`, `hr07a-fptshop-mapping-synthetic.xlsx`)
 * và Inside trả mock `ict-hr-profile`. Dev EKS gọi aegis thật (AGENTOS_MCP_AEGIS_BASE_URL có trên
 * cluster): mã NV giả bị Inside trả 404 và aegis chỉ nhận token đăng nhập qua SSO công ty; tệp lưu
 * sẵn trên CI là file quy đổi của BU (form VH_36 / VH_KXĐ, không phải VH_36T&KXĐ của fixture). Khi
 * đó chạy chế độ dữ liệu thật:
 *   E2E_HR07A_FPTSHOP_SSO=<persona sso.* trong E2E_PASSWORD_FILE, vd sso.fptshop>;
 *   E2E_HR07A_FPTSHOP_CONTRACT_LIST=<xlsx 11 cột (1.4.0), mã thật, ngoài repo>;
 *   E2E_HR07A_FPTSHOP_EXPECT='{"Bị loại":0,"Cảnh báo":0,"files":["hr07a-fptshop-hdld12t-HD-THOI-HAN-12-THANG.xlsx", …]}'.
 * E2E_HR07A_FPTSHOP_SAMPLE=<tên file mẫu đã lưu cho contract_list> ⇒ bấm "Tải file mẫu" và kiểm tải được.
 *
 * Chạy: `npx playwright test --project=hr-07a-fptshop` (env E2E_* do `scripts/e2e-local.sh` đặt).
 */
import { expect, test } from "@playwright/test";
import { guideSession } from "./helpers/guideRun";
import { downloadedBytes, expectReports, expectResultTables, settle, ssoSession, submitRun } from "./helpers/hr07aRun";

const HR = process.env.E2E_HR07A_FPTSHOP_USER ?? "hr.operator";
const WORKFLOW = "wf_hr_07a_fptshop.fptshop";
const SSO = process.env.E2E_HR07A_FPTSHOP_SSO?.trim() || "";
const EXPECT_SAMPLE = process.env.E2E_HR07A_FPTSHOP_SAMPLE?.trim() || "";
const EXPECT = JSON.parse(process.env.E2E_HR07A_FPTSHOP_EXPECT || "null") as
  ({ files: string[] } & Record<string, number | string[]>) | null;
const CONTRACT_LIST = process.env.E2E_HR07A_FPTSHOP_CONTRACT_LIST?.trim() || new URL(
  "../../tests/fixtures/workflow_golden/files/hr07a-fptshop-contract-list-synthetic.xlsx", import.meta.url,
).pathname;
/** Ô tệp có mẫu cố định: file quy đổi (hdld_mapping) + 7 mẫu import (tpl_*; AD-28 HĐTV BO + FO). */
const STORED_INPUTS = 8;
/** Tiêu đề bảng kết quả (`result_steps`) → số dòng của lô synthetic (golden h07af_batch_two_entities). */
const RESULT_ROWS: Record<string, number> = EXPECT
  ? { "Bị loại": Number(EXPECT["Bị loại"]), "Cảnh báo": Number(EXPECT["Cảnh báo"]) }
  : { "Bị loại": 10, "Cảnh báo": 2 };
/** Nhãn cột của từng bảng (`result_steps[].labels`, theo thứ tự `columns`). */
const RESULT_HEADERS: Record<string, string[]> = {
  "Bị loại": ["Mã NV", "Tên NV", "Pháp nhân", "Mã loại HĐ mới", "Mã mẫu PL", "Lý do"],
  "Cảnh báo": ["Mã NV", "Tên NV", "Cảnh báo"],
};
/** Một file mỗi form eContract (tên đã chuẩn hoá như golden: "&" ⇒ "_"). */
const OUTPUTS = EXPECT?.files ?? [
  "hr07a-fptshop-hdtv-FRTVH-HĐTV.xlsx",  // Việt Hàn: dòng 0004 trống Khối ⇒ HĐTV - BO
  "hr07a-fptshop-hdtv-fo-FO-HDTV-MOCK.xlsx",  // FPT SHOP 0701, chức danh Khối FO (AD-28)
  "hr07a-fptshop-hdld12t-VH_12T.xlsx",
  "hr07a-fptshop-hdld36t-HD_THOI-HAN-36-THANG.xlsx",
  "hr07a-fptshop-hdld36t-VH_36T_KXĐ.xlsx",
  "hr07a-fptshop-hdkxd-HD_KHONG_XAC_DINH_THOI_HAN.xlsx",
  "hr07a-fptshop-pl-chuc-danh-PLHD_CHUCDANH_VER2.xlsx",
  "hr07a-fptshop-pl-bo-nhiem-PHU_LUC_BO_NHIEM_VER2.xlsx",
];
/** Ngân sách chờ lượt chạy (< timeout 900 s của project: còn chỗ cho 8 lần tải ≤ 60 s). */
const SETTLE_MS = 300_000;

test.describe.serial("HR-07a FPT Shop — file import eContract theo form qua Portal", () => {
  test("chạy với 8 tệp lưu sẵn + danh sách ký ⇒ Bị loại 10, Cảnh báo 2, 8 file theo form tải được", async ({ browser }) => {
    const page = SSO ? await ssoSession(browser, SSO, "E2E_HR07A_FPTSHOP_SSO") : await guideSession(browser, HR);
    await page.goto(`/workflows/${WORKFLOW}`);
    await page.getByRole("button", { name: "Chạy quy trình" }).click();
    await expect(page.getByText(/Đang dùng mẫu đã lưu/)).toHaveCount(STORED_INPUTS, { timeout: 60_000 });
    // 1.2.0: no typed run input — the form has no text box to fill (AD-17, AD-18).
    await expect(page.locator('form input[type="text"]:visible')).toHaveCount(0);

    const sample = page.getByTestId("sample-download-contract_list");
    await expect(sample, "nút «Tải file mẫu» của danh sách ký").toBeVisible({ timeout: 60_000 });
    if (EXPECT_SAMPLE) {  // run-input-sample-file R-4: "Tải file mẫu" downloads the saved sample
      await expect(sample).toContainText(EXPECT_SAMPLE);
      const bytes = await downloadedBytes(page, sample.getByRole("button", { name: /Tải file mẫu/ }));
      console.log(`[hr-07a-fptshop] file mẫu ${EXPECT_SAMPLE}: ${bytes} B`);
      expect(bytes).toBeGreaterThan(0);
    }

    const runId = await submitRun(page, "contract_list", CONTRACT_LIST);
    const status = await settle(page, runId, SETTLE_MS);
    console.log(`[hr-07a-fptshop] run=${runId} status=${status}`);
    expect(status).toBe("succeeded");

    await page.goto(`/runs/${runId}`);
    await expectResultTables(page, RESULT_ROWS, RESULT_HEADERS);
    await expectReports(page, runId, "hr07a-fptshop-", OUTPUTS, "hr-07a-fptshop");
  });
});
