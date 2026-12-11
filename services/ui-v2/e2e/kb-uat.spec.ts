/**
 * Lane `kb-uat` — phần TỰ ĐỘNG HOÁ ĐƯỢC của bộ nghiệm thu nghiệp vụ
 * `docs/guides/kb-uat-pack.html` (spec kb-faq-admin-restore **T-13**: R-11, kèm R-8 · R-9 · R-10).
 *
 * Chạy trên CLUSTER SỐNG dev EKS (`scripts/e2e-local.sh --only kb_uat`) QUA INGRESS, phiên cookie
 * BFF thật (ADR-0068), Temporal + MinIO + model thật — KHÔNG `uvicorn`/test client, KHÔNG mock
 * (rules §5.8). Đăng nhập bằng ba vai HR trên realm seed (`infra/keycloak/realm-export.json`,
 * mật khẩu dev `demo`): hr.operator → Cấp 1 · hr.lead → Cấp 2 của chuỗi 2 cấp v2 (spec
 * kb-doc-faq-lifecycle) · hr.approver → người hỏi chatbot — MỘT lần mỗi vai ở `kb-uat-hr.setup.ts`, sau đó dùng
 * `storageState` (giới hạn 10 lần đăng nhập/phút/tài khoản của core).
 *
 *   PLAYWRIGHT_BASE_URL=https://agentos.test:8443 npx playwright test --project=kb-uat
 *   bash scripts/e2e-local.sh --only kb_uat            # (+ kiểm điều kiện OCR của cụm)
 *
 * Tên mỗi test bắt đầu bằng mã dòng UAT (`UAT-10.5 …`) — bảng ánh xạ dòng → test nằm trong
 * chính bộ UAT. Dòng v2 (mục 1–9) đã có test ở lane `kb` / `kb-admin` thì KHÔNG lặp lại ở đây.
 *
 * DỮ LIỆU: chỉ văn bản TỔNG HỢP mang mốc `KBUAT…` (không nội dung HR thật). Dọn dẹp: test
 * `UAT-Z` cuối tệp xoá mềm mọi văn bản `KBUAT…` qua đúng thao tác "Gỡ" / "Bỏ" của sản phẩm
 * (rút FAQ dẫn xuất theo), kể cả phần lần chạy trước bỏ lại. Không đụng cài đặt `kb.faq.*`.
 */
import { expect, test, type Locator, type Page } from "@playwright/test";
import {
  api, askAndWait, CITATION_OPEN_ORIGINAL, fillUploadRequired, HR_USERS, INGEST_TIMEOUT, KB_CATEGORY,
  openTab, pickAnyScope, pickUploadScope,
} from "./helpers/kb";
import {
  archiveLaneDocs, findDoc, HR_AUTH_STATE, laneDocLive, ocrUnavailableReason, scannedPolicyPdf, uatMarker,
  uatQaDoc,
} from "./helpers/kbUat";
import { faqRow, getDoc, getFaq, openDocDetail, openDocRow } from "./helpers/kbLifecycle";

// ════════════════════════════════════════════════════════════════════════════
// UAT-10.1 · R-10 — "Quản trị kho văn bản" là mục thứ 3 của menu
// ════════════════════════════════════════════════════════════════════════════
test.describe("Menu (R-10)", () => {
  for (const role of ["operator", "approver"] as const) {
    test.describe(HR_USERS[role].username, () => {
      test.use({ storageState: HR_AUTH_STATE[role] });

      test(`UAT-10.1 · ${HR_USERS[role].username} (kb.admin): Quản trị kho văn bản ở vị trí 3, ngay sau Hỏi đáp quy định`, async ({ page }) => {
        await page.goto("/kb-chat");
        const links = page.getByRole("navigation", { name: "Điều hướng chính" }).getByRole("link");
        await expect(links.nth(2)).toHaveText(/Quản trị kho văn bản/, { timeout: 30_000 });
        await expect(links.nth(1)).toHaveText(/Hỏi đáp quy định/);
        await expect(links.nth(0)).toHaveText(/Giới thiệu chung/);
        await links.nth(2).click();
        await expect(page).toHaveURL(/\/kb-admin$/);
        await expect(page.getByRole("heading", { name: "Quản trị kho văn bản" })).toBeVisible();
      });
    });
  }
});

// ════════════════════════════════════════════════════════════════════════════
// UAT-10.2 … 10.9 — nạp → FAQ của văn bản → chuỗi 2 cấp (v2 R-50) → hỏi đáp → gỡ
//
// v2 (spec kb-doc-faq-lifecycle): chuỗi duyệt CỐ ĐỊNH 2 cấp — Cấp 1 (hr.operator) duyệt
// ⇒ Chờ duyệt, Cấp 2 (hr.lead) duyệt ⇒ Đã duyệt (tra cứu). Bước 3 "GĐ/PGĐ phát hành" của
// chuỗi 3 bước cũ không còn (UAT-10.7 cũ gộp vào 10.6). Hàng chờ theo bước cũ được thay bằng
// tab con Cấp 1 / Cấp 2 / Tất cả của tab FAQ; thao tác văn bản nằm ở màn chi tiết văn bản.
// ════════════════════════════════════════════════════════════════════════════
const chain = { m: "", title: "", scope: "", docId: 0, faqId: 0, question: "", edited: "" };

/**
 * Biểu mẫu "Thêm văn bản" v2 (R-28): mã văn bản, ngày hiệu lực, danh mục, phạm vi đều bắt
 * buộc. Danh mục HR chọn theo `slug` (id đọc từ `GET /kb/categories`, không hardcode).
 */
async function uploadUatDoc(page: Page, file: Parameters<Locator["setInputFiles"]>[0],
  title: string, code: string): Promise<string> {
  await openTab(page, "Văn bản");
  await page.getByRole("button", { name: "Thêm văn bản" }).click();
  await page.getByLabel("Tệp văn bản").setInputFiles(file);
  await page.getByLabel("Tiêu đề").fill(title);
  await page.getByLabel("Mã văn bản").fill(code);
  await fillUploadRequired(page, KB_CATEGORY.hr);
  const scope = await pickUploadScope(page);
  await page.getByRole("button", { name: "Tải lên" }).click();
  return scope;
}

test.describe.serial("Chuỗi HR: nạp → sửa & duyệt Cấp 1 → duyệt Cấp 2 → gỡ", () => {
  test.describe("Cấp 1 · hr.operator", () => {
    test.use({ storageState: HR_AUTH_STATE.operator });

    test("UAT-10.2 · nạp văn bản ⇒ FAQ tự sinh ở Mở (hàng chờ Cấp 1), chưa tra cứu", async ({ page }) => {
      chain.m = uatMarker();
      const doc = uatQaDoc(chain.m);
      chain.title = `Quy dinh truc le ${chain.m}`;
      chain.question = doc.question;

      chain.scope = await uploadUatDoc(page, doc.file, chain.title, `QD-${chain.m}`);
      await expect(page.getByText("Đã xử lý xong — văn bản sẵn dùng."))
        .toBeVisible({ timeout: INGEST_TIMEOUT });

      // FAQ sinh ở activity SAU ingest — bất đồng bộ ⇒ poll qua API, assertion trên UI.
      await expect(async () => {
        const d = await findDoc(page, chain.m);
        expect(d, "văn bản vừa nạp chưa có trong kho").toBeTruthy();
        chain.docId = (d as { id: number }).id;
        const r = await api<{ faq?: { id: number; review_state?: string }[] }>(
          page, "get", `/kb/faq?q=${encodeURIComponent(chain.m)}&limit=10`);
        const hit = (r.json?.faq ?? [])[0];
        expect(hit, "cổng chưa sinh FAQ cho văn bản này").toBeTruthy();
        expect(hit.review_state, "FAQ tự sinh phải ở Mở, không vào tra cứu ngay").toBe("open");
        chain.faqId = hit.id;
      }).toPass({ timeout: INGEST_TIMEOUT, intervals: [3_000] });

      // Cấp 1 mở tab FAQ ⇒ mặc định tab con Cấp 1, FAQ Mở có nút Duyệt.
      await openTab(page, "FAQ");
      await expect(page.getByTestId("faq-sub-c1")).toHaveAttribute("aria-selected", "true", { timeout: 30_000 });
      await expect(faqRow(page, chain.faqId).getByRole("button", { name: `Duyệt FAQ #${chain.faqId}` }))
        .toBeVisible({ timeout: 30_000 });
    });

    test("UAT-10.3 · xem FAQ của một văn bản: lọc 'Văn bản nguồn' ra đúng FAQ của nó", async ({ page }) => {
      await openTab(page, "FAQ");
      await page.getByLabel("Văn bản nguồn").fill(chain.m);
      await page.getByRole("listbox", { name: "Kết quả tìm văn bản" })
        .getByRole("option").filter({ hasText: chain.m }).first().click();
      await page.getByTestId("faq-sub-all").click();
      const table = page.getByTestId("faq-table");
      await expect(table.getByTestId(`faq-row-${chain.faqId}`)).toBeVisible({ timeout: 30_000 });
      // Mọi dòng còn lại trong bảng đều thuộc ĐÚNG văn bản đó (không lọt văn bản khác).
      const rows = table.locator('[data-testid^="faq-row-"]');
      const n = await rows.count();
      const r = await api<{ faq?: { id: number }[] }>(
        page, "get", `/kb/faq?document_id=${chain.docId}&limit=200`);
      const ofDoc = new Set((r.json?.faq ?? []).map((f) => `faq-row-${f.id}`));
      for (let i = 0; i < n; i += 1) {
        const id = await rows.nth(i).getAttribute("data-testid");
        expect(ofDoc.has(id ?? ""), `${id} không thuộc văn bản #${chain.docId}`).toBeTruthy();
      }
    });

    test("UAT-10.4 · Cấu hình → Chuỗi duyệt: chuỗi cố định 2 cấp, Cấp 1 chỉ xem", async ({ page }) => {
      await openTab(page, "Chuỗi duyệt");
      await expect(page.getByText("Chuỗi duyệt cố định 2 cấp cho mọi phòng ban.")).toBeVisible({ timeout: 30_000 });
      // v2 R-27: không còn thêm bước / quy tắc tách người duyệt.
      await expect(page.getByRole("columnheader", { name: "Tách người duyệt" })).toHaveCount(0);
      // R-48: vai không có kb.config thấy ghi chú chỉ đọc.
      await expect(page.getByTestId("kb-config-read-only")).toBeVisible();
    });

    test("UAT-10.5 · Cấp 1 sửa câu hỏi rồi Duyệt ⇒ Chờ duyệt (sang hàng chờ Cấp 2)", async ({ page }) => {
      await openTab(page, "FAQ");
      const row = faqRow(page, chain.faqId);
      await expect(row).toBeVisible({ timeout: 30_000 });
      await row.getByRole("button", { name: `Sửa FAQ #${chain.faqId}` }).click();

      const dialog = page.getByRole("dialog", { name: `Sửa FAQ #${chain.faqId}` });
      const q = dialog.getByLabel("Câu hỏi");
      await expect(q).toHaveValue(chain.question, { timeout: 30_000 });
      chain.edited = `Truc ngay le theo quy dinh ${chain.m} duoc phu cap bao nhieu?`;
      await q.fill(chain.edited);
      await dialog.getByRole("button", { name: "Lưu", exact: true }).click();
      await expect(dialog).toHaveCount(0, { timeout: 30_000 });

      const after = await api<{ question: string; edited_by: string | null }>(
        page, "get", `/kb/faq/${chain.faqId}`);
      expect(after.json.question).toBe(chain.edited);
      expect(after.json.edited_by, "lần sửa phải ghi đúng người sửa").toBe(HR_USERS.operator.username);

      // Cùng người vừa sửa bấm Duyệt: chuỗi 2 cấp không tách người sửa / người duyệt.
      await faqRow(page, chain.faqId).getByRole("button", { name: `Duyệt FAQ #${chain.faqId}` }).click();
      await expect(async () => {
        // `review_state` nằm trên mục danh sách, không trên chi tiết FAQ (`getFaq` gộp cả hai).
        expect((await getFaq(page, chain.faqId)).review_state, "Cấp 1 duyệt ⇒ Chờ duyệt").toBe("pending");
      }).toPass({ timeout: 30_000, intervals: [2_000] });
    });
  });

  test.describe("Cấp 2 · hr.lead", () => {
    test.use({ storageState: HR_AUTH_STATE.lead });

    test("UAT-10.6 · Trưởng bộ phận duyệt ở hàng chờ Cấp 2 ⇒ Đã duyệt, văn bản vào tra cứu", async ({ page }) => {
      await openTab(page, "FAQ");
      await expect(page.getByTestId("faq-sub-c2")).toHaveAttribute("aria-selected", "true", { timeout: 30_000 });
      const btn = faqRow(page, chain.faqId).getByRole("button", { name: `Duyệt FAQ #${chain.faqId}` });
      await expect(btn).toBeVisible({ timeout: 30_000 });
      await btn.click();
      await expect(async () => {
        const f = await getFaq(page, chain.faqId);
        expect(f.review_state, "Cấp 2 duyệt ⇒ Đã duyệt").toBe("approved");
        expect(f.status).toBe("published");
      }).toPass({ timeout: 60_000, intervals: [2_000] });
      await expect(async () => {
        expect((await getDoc(page, chain.docId)).serving, "văn bản phải vào tra cứu").toBe(true);
      }).toPass({ timeout: 60_000, intervals: [2_000] });
    });
  });

  test.describe("hỏi đáp · hr.approver", () => {
    test.use({ storageState: HR_AUTH_STATE.approver });

    test("UAT-10.8 · hỏi đúng câu vừa duyệt: trả lời theo FAQ, có căn cứ, hỏi lại vẫn vậy", async ({ page }) => {
      await page.goto("/kb-chat");
      await expect(page.getByLabel("Câu hỏi của anh chị")).toBeVisible({ timeout: 30_000 });
      const select = page.getByLabel("Phạm vi áp dụng", { exact: true });
      const byLabel = select.locator("option").filter({ hasText: chain.scope.split("(")[0].trim() });
      if (chain.scope && (await byLabel.count())) {
        await select.selectOption((await byLabel.first().getAttribute("value")) as string);
      } else {
        await pickAnyScope(page);
      }
      const BUSY = /Em đang bận xíu|thử lại sau một chút/;
      for (const turn of [1, 2]) {
        const bubble = await askAndWait(page, chain.edited);
        const text = (await bubble.textContent()) ?? "";
        expect(text, BUSY.test(text)
          ? `tầng guard/model không khả dụng ở lượt ${turn} — "Không kiểm được", không phải lỗi FAQ`
          : `lượt ${turn}: FAQ đã duyệt nhưng không được dùng. reply=${text.slice(0, 300)}`)
          .toMatch(/145[.,]?000/);
        await expect(bubble.getByRole("button", { name: CITATION_OPEN_ORIGINAL }).first(),
          "câu trả lời không có căn cứ (UAT 2.1)").toBeVisible();
      }
    });
  });

  test.describe("gỡ · hr.lead", () => {
    test.use({ storageState: HR_AUTH_STATE.lead });

    test("UAT-10.9 · gỡ văn bản (màn chi tiết): hộp xác nhận nói trước số FAQ bị rút, gỡ xong FAQ rời câu trả lời", async ({ page }) => {
      const actions = await openDocDetail(page, chain.docId);
      await actions.getByRole("button", { name: `Gỡ văn bản: ${chain.title}` }).click();
      const dialog = page.getByRole("dialog", { name: "Gỡ văn bản" });
      await expect(dialog.getByText("Sẽ rút 1 câu hỏi đáp đang phục vụ nhân viên."))
        .toBeVisible({ timeout: 30_000 });
      // v2: lý do gỡ bắt buộc.
      await dialog.getByLabel(/Lý do gỡ/).fill("UAT: văn bản thử nghiệm");
      await dialog.getByRole("button", { name: "Gỡ văn bản", exact: true }).click();
      await expect(dialog.getByText(/Đã thực hiện — rút 1 câu hỏi đáp/)).toBeVisible({ timeout: 30_000 });
      // Nút chữ "Đóng" ở chân hộp (nút ✕ ở góc cũng mang nhãn "Đóng" nhưng không có chữ).
      await dialog.getByText("Đóng", { exact: true }).click();
      await expect(dialog).toHaveCount(0);
      await expect(async () => {
        expect((await getDoc(page, chain.docId)).lifecycle_status).toBe("removed");
      }).toPass({ timeout: 30_000, intervals: [2_000] });
      const faq = await api<{ status: string }>(page, "get", `/kb/faq/${chain.faqId}`);
      expect(faq.json.status, "FAQ của văn bản đã gỡ vẫn đang phục vụ").not.toBe("published");
    });
  });
});

// ════════════════════════════════════════════════════════════════════════════
// UAT-10.10 · QMS — v2 R-33: không còn "Chỉ lưu liên kết"; QMS đọc nội dung một lần
// ════════════════════════════════════════════════════════════════════════════
test.describe("QMS", () => {
  test.use({ storageState: HR_AUTH_STATE.lead });

  test("UAT-10.10 · 'Liên kết QMS': không có tuỳ chọn 'Chỉ lưu liên kết', ghi chú đọc nội dung một lần", async ({ page }) => {
    await openTab(page, "Văn bản");
    await page.getByRole("button", { name: "Thêm văn bản" }).click();
    await page.getByRole("radio", { name: /Liên kết QMS/ }).check();
    await expect(page.getByLabel("Liên kết văn bản")).toBeVisible();
    await expect(page.getByLabel("Chỉ lưu liên kết, không lấy nội dung")).toHaveCount(0);
    await expect(page.getByText(/hệ thống đọc nội dung một lần lúc tải lên/).first()).toBeVisible();
    await expect(page.getByRole("button", { name: "Thêm bằng liên kết" })).toBeVisible();
  });
});

// ════════════════════════════════════════════════════════════════════════════
// UAT-10.12 / 10.13 · R-8 — "Chờ duyệt OCR": Duyệt ⇒ Hiệu lực · Từ chối ⇒ Từ chối OCR
// v2 R-30: duyệt / từ chối OCR CHỈ ở tab "Nội dung đã trích" của màn chi tiết văn bản.
// ════════════════════════════════════════════════════════════════════════════
test.describe("OCR (R-8)", () => {
  test.use({ storageState: HR_AUTH_STATE.lead });

  test("UAT-10.12/10.13 · bản scan vào 'Chờ duyệt OCR'; Duyệt ⇒ Hiệu lực, Từ chối ⇒ Từ chối OCR", async ({ page, browser }) => {
    const unavailable = ocrUnavailableReason();
    // "Không kiểm được" ≠ "Đạt": test được ghi là SKIPPED kèm lý do, không bao giờ passed.
    test.skip(unavailable !== null, `Không kiểm được (R-8) trên cụm này: ${unavailable}`);
    test.setTimeout(20 * 60_000);

    const docs = [uatMarker(), `${uatMarker()}B`];
    for (const m of docs) {
      await uploadUatDoc(page, await scannedPolicyPdf(browser, m), `Ban scan ${m}`, `QD-${m}`);
      await expect(page.getByRole("alert")).toHaveCount(0, { timeout: 5_000 });
    }
    // OCR (tier vision) chạy trong activity ingest — poll tới kết cục, không chờ mù.
    const ids: number[] = [];
    for (const m of docs) {
      await expect(async () => {
        const d = await findDoc(page, m);
        expect(d, `bản scan ${m} chưa có trong kho`).toBeTruthy();
        const full = await getDoc(page, (d as { id: number }).id);
        expect(full.lifecycle_status, `bản scan ${m} chưa tới hàng chờ OCR`).toBe("ocr_review");
        ids[docs.indexOf(m)] = full.id;
      }).toPass({ timeout: INGEST_TIMEOUT, intervals: [5_000] });
    }

    // Danh sách chỉ có nút "Đọc nội dung để duyệt OCR" (mở Nội dung đã trích), không có nút duyệt.
    const row = await openDocRow(page, `Ban scan ${docs[0]}`, ids[0]);
    await expect(row.getByRole("button", { name: `Duyệt văn bản OCR: Ban scan ${docs[0]}` })).toHaveCount(0);
    await row.getByRole("button", { name: `Đọc nội dung để duyệt OCR: Ban scan ${docs[0]}` }).click();
    const review = page.getByTestId("doc-ocr-review");
    await review.getByRole("button", { name: `Duyệt văn bản OCR: Ban scan ${docs[0]}` }).click();
    await expect(async () => {
      expect((await getDoc(page, ids[0])).lifecycle_status).toBe("effective");
    }).toPass({ timeout: 60_000, intervals: [2_000] });

    // Vòng đời (UC4): "Từ chối OCR" là trạng thái cuối ⇒ hỏi lại trong hộp thoại.
    await openDocDetail(page, ids[1], "content");
    await page.getByTestId("doc-ocr-review")
      .getByRole("button", { name: `Từ chối duyệt OCR: Ban scan ${docs[1]}` }).click();
    await page.getByRole("dialog").getByRole("button", { name: "Từ chối OCR", exact: true }).click();
    await expect(async () => {
      expect((await getDoc(page, ids[1])).lifecycle_status).toBe("ocr_rejected");
    }).toPass({ timeout: 60_000, intervals: [2_000] });
  });
});

// ════════════════════════════════════════════════════════════════════════════
// UAT-Z · dọn dẹp — không còn văn bản KBUAT nào ngoài trạng thái "Đã gỡ"
// ════════════════════════════════════════════════════════════════════════════
test.describe("Dọn dẹp", () => {
  test.use({ storageState: HR_AUTH_STATE.lead });

  test("UAT-Z · xoá mềm mọi văn bản của lane (kể cả lần chạy trước)", async ({ page }) => {
    const { report, errors } = await archiveLaneDocs(page);
    test.info().annotations.push({ type: "cleanup", description: report.join(" · ") || "(trống)" });
    expect(errors, `dọn dẹp lỗi: ${errors.join(" | ")}`).toEqual([]);
    const after = await api<{ documents?: { id: number; title: string; status: string; lifecycle_status?: string | null }[] }>(
      page, "get", "/kb/documents?q=KBUAT&limit=200");
    const live = (after.json?.documents ?? [])
      .filter((d) => d.title.includes("KBUAT") && laneDocLive(d));
    expect(live, `còn văn bản lane chưa gỡ: ${JSON.stringify(live)}`).toHaveLength(0);
  });
});
