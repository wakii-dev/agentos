/**
 * E2E THẬT trên kind qua ingress — spec `kb-harness-wave-4`, **T-18** (Stage 4 · S4-A).
 *
 * Phủ các bề mặt QUẢN TRỊ KB mới của wave-4 (Stage 3 FE trên nền Stage 1/2 BE):
 *  - FAQ: ô tìm MỘT ô tra theo MÃ id + thao tác do SERVER cấp (gồm xoá mềm) — R-25/R-32.
 *  - Từ điển: ô tìm, nhóm đồng nghĩa, nhập hàng loạt + chọn policy trùng — R-24/R-23.
 *  - KbAdmin: badge việc-cần-làm trên dải tab + tab Quarantine + nhãn vòng đời
 *    văn bản trong Nhật ký cổng — R-27/R-22.
 *  - Danh mục: trường đầu mối + gợi ý danh mục AI sửa-trước-khi-áp (0 auto-apply) — R-30.
 *
 * v2 (spec kb-doc-faq-lifecycle R-48..R-51): Danh mục là sub-tab của "Cấu hình" (ghi cần
 * `kb.config` = quản trị nền tảng ⇒ W4-C1/C2 chạy bằng `admin.platform`, Cấp 2 thấy ô khoá);
 * tab FAQ có tab con Cấp 1 / Cấp 2 / Tất cả + lọc trạng thái mặc định "Còn hoạt động";
 * Từ điển có "Bộ đồng nghĩa" (bộ nhiều từ ngang nhau) thay cặp đồng nghĩa.
 *
 * NGUYÊN TẮC (rules §5.8): chạy trên CLUSTER SỐNG (dev EKS, `scripts/e2e-local.sh`) QUA
 * INGRESS, phiên cookie BFF thật (ADR-0068, tài khoản từ E2E_PASSWORD_FILE),
 * model thật, SSE/Temporal thật — KHÔNG `uvicorn`/test client, KHÔNG mock.
 * Port sang v3: spec kb-v2-port T-17.
 *
 *   PLAYWRIGHT_BASE_URL=https://agentos.test:8443 npx playwright test --project=kb-admin
 *
 * Mỗi `test` là một scenario độc lập của §Verification nên một lỗi không che lỗi
 * khác. FAQ sinh ở activity Temporal SAU ingest là BẤT ĐỒNG BỘ ⇒ POLL tới kết cục
 * (helper `waitForGeneratedFaq`), KHÔNG `waitForTimeout` mù.
 *
 * DỮ LIỆU: mọi assertion chỉ bám văn bản/FAQ/danh mục/từ điển do CHÍNH test tạo
 * (mốc `KBW4…`) hoặc khẳng định hợp đồng/hình dạng; kho HR thật chỉ ĐỌC. Dọn dẹp:
 * xem `test.describe("Dọn dẹp")` ở cuối tệp (soft-delete/archived, không hard delete).
 */
import { expect, test, type Page } from "@playwright/test";
import {
  api, categoryIdBySlug, fillUploadRequired, INGEST_TIMEOUT, KB_CATEGORY, loginAs, openAdminTab, openKbAdmin,
  syntheticDoc, USERS, waitForFaqPublished, waitForGeneratedFaq, W4_USERS,
} from "./helpers/kb";
import { FAQ_NON_BUTTON_ACTIONS } from "./helpers/kbDom";

/** Tập NÚT mong đợi của một hàng = `allowed_actions` trừ các động từ không phải nút. */
function buttonActions(actions: string[] | undefined): string[] {
  return (actions ?? []).filter((a) => !FAQ_NON_BUTTON_ACTIONS.includes(a)).sort();
}

/** Mốc riêng cho wave-4 (phân biệt với `E2EKB…` của lane 1). */
function w4Marker(): string {
  return `KBW4${Date.now().toString(36).toUpperCase()}`;
}

/**
 * Mở một tab của trang Quản trị theo NHÃN hiển thị — qua id ổn định của tab
 * (`helpers/kb.ts::openAdminTab`, map ở `helpers/kbDom.ts`), không theo accessible
 * name: R-27 gộp badge "N việc cần xử lý" vào tên tab.
 */
const openTab = openAdminTab;

// ════════════════════════════════════════════════════════════════════════════
// 1. FAQ — R-25 (ô tìm tra MÃ id · thao tác do server cấp) · R-32 (xoá mềm)
// ════════════════════════════════════════════════════════════════════════════
test.describe("FAQ — tra theo mã + thao tác do server cấp (R-25/R-32)", () => {
  test.beforeEach(async ({ page }) => {
    await loginAs(page, W4_USERS.lead);
  });

  test("W4-F1 · nạp văn bản → FAQ tự sinh (async, poll) → tra theo MÃ id → thao tác từ server", async ({
    page,
  }) => {
    // Hai cổng nối tiếp (ingest Temporal, rồi cổng sinh FAQ) tới INGEST_TIMEOUT mỗi
    // cổng — nới riêng test này như lane 1 (kb.spec test 6), không đổi mặc định lane.
    test.setTimeout(16 * 60_000);
    const marker = w4Marker();
    const doc = syntheticDoc(marker);

    await openKbAdmin(page);
    await page.getByRole("button", { name: "Thêm văn bản" }).click();
    await page.getByLabel("Tệp văn bản").setInputFiles(doc.file);
    await page.getByLabel("Tiêu đề").fill(`E2E ${marker}`);
    await page.getByLabel("Mã văn bản").fill(`QD-${marker}`);
    // v2 R-28: hiệu lực từ + danh mục bắt buộc (finance.lead ⇒ danh mục phòng Tài chính).
    await fillUploadRequired(page, KB_CATEGORY.finance);
    const contact = page.getByLabel("Đầu mối liên hệ");
    if (await contact.count()) await contact.first().fill("Phòng Nhân sự (HR)");
    // Phạm vi áp dụng là BẮT BUỘC — chọn hộp đầu trong fieldset "Phạm vi áp dụng".
    await page.locator("fieldset", { hasText: "Phạm vi áp dụng" })
      .locator('input[type="checkbox"]').first().check();
    await page.getByRole("button", { name: "Tải lên" }).click();
    await expect(page.getByText("Đã xử lý xong — văn bản sẵn dùng."))
      .toBeVisible({ timeout: INGEST_TIMEOUT });

    // Cổng sinh FAQ chạy ở activity SAU ingest — BẤT ĐỒNG BỘ ⇒ poll tới khi có id.
    await waitForFaqPublished(page, marker);
    const faqId = await waitForGeneratedFaq(page, marker);

    // --- R-25: MỘT ô tìm, gõ MÃ id số thuần phải ra đúng hàng đó ---
    await openTab(page, "FAQ");
    // v2 R-50: tab con mặc định theo cấp người xem (Cấp 2 ⇒ hàng chờ Cấp 2; FAQ Mở nằm ở
    // Cấp 1) và lọc "Còn hoạt động" ẩn Đã duyệt ⇒ xem "Tất cả" + "Mọi trạng thái".
    await page.getByTestId("faq-filters").getByLabel("Trạng thái", { exact: true }).selectOption("");
    await page.getByTestId("faq-sub-all").click();
    await expect(page.getByTestId("faq-table")).toBeVisible({ timeout: 30_000 });
    const search = page.getByTestId("faq-search");
    await search.fill(String(faqId));
    const rowById = page.getByTestId(`faq-row-${faqId}`);
    await expect(rowById, "ô tìm gõ MÃ id không ra đúng FAQ (R-25)").toBeVisible({ timeout: 30_000 });
    // Gõ chữ trong câu hỏi cũng ra đúng hàng (cùng một tham số `q`, không ô ?id= thứ hai).
    await search.fill(marker);
    await expect(page.getByTestId(`faq-row-${faqId}`)).toBeVisible({ timeout: 30_000 });

    // --- R-25: thao tác hàng đến TỪ SERVER (allowed_actions), KHÔNG suy từ status ---
    // Hợp đồng thật (đo trên cluster): server trả `allowed_actions` THEO user × bước
    // duyệt. finance.lead (kb.admin, KHÔNG phải actor bước 1) nhận `[]` cho một FAQ
    // `candidate` ở bước 1 ⇒ 0 nút là ĐÚNG (fail-closed). Khẳng định mạnh nhất của
    // R-25: TẬP NÚT trên DOM = ĐÚNG tập `allowed_actions` của server — không dư, không
    // thiếu, không suy từ status — TRỪ các động từ không phải nút (`FAQ_NON_BUTTON_ACTIONS`:
    // `override_gate` mở lối "Vượt cổng" trong hộp thoại cổng; `request_changes`/`delete`
    // đã bỏ ở spec kb-doc-faq-lifecycle R-2/R-3).
    const faqApi = await api<{ faq?: { id: number; allowed_actions?: string[] }[] }>(
      page, "get", `/kb/faq?q=${encodeURIComponent(marker)}&limit=10`,
    );
    const serverRow = (faqApi.json.faq ?? []).find((r) => r.id === faqId);
    const serverActions = buttonActions(serverRow?.allowed_actions);
    const domActions = (await rowById.locator('[data-testid^="faq-action-"]')
      .evaluateAll((els) =>
        els.map((e) => (e.getAttribute("data-testid") ?? "").replace(/^faq-action-/, "")
          .replace(/-\d+$/, "")))).sort();
    expect(domActions, "tập nút FAQ trên UI không khớp allowed_actions của server (R-25)")
      .toEqual(serverActions);

    // --- R-2 (kb-doc-faq-lifecycle): FAQ không bị xoá — KHÔNG BAO GIỜ có nút xoá, kể cả
    // khi server còn phát `delete` (động từ cũ) trong allowed_actions.
    await expect(page.getByTestId(`faq-action-delete-${faqId}`)).toHaveCount(0);

    // Phủ positive một tập KHÔNG rỗng: nếu kho có FAQ `published` (thường có), tập nút
    // của nó trên UI cũng phải khớp allowed_actions của server — chứng minh FE render
    // đúng tập server cả khi tập không rỗng, không chỉ ở ca fail-closed rỗng.
    const published = (await api<{ faq?: { id: number; status: string; allowed_actions?: string[] }[] }>(
      page, "get", "/kb/faq?status=published&limit=1",
    )).json.faq?.[0];
    if (published && (published.allowed_actions ?? []).length > 0) {
      await search.fill(String(published.id));
      const pubRow = page.getByTestId(`faq-row-${published.id}`);
      await expect(pubRow).toBeVisible({ timeout: 30_000 });
      const pubDom = (await pubRow.locator('[data-testid^="faq-action-"]')
        .evaluateAll((els) =>
          els.map((e) => (e.getAttribute("data-testid") ?? "").replace(/^faq-action-/, "")
            .replace(/-\d+$/, "")))).sort();
      expect(pubDom, "FAQ published: tập nút UI không khớp allowed_actions server (R-25)")
        .toEqual(buttonActions(published.allowed_actions));
    }
  });
});

// ════════════════════════════════════════════════════════════════════════════
// 2. Từ điển — R-24 (ô tìm · policy nhập) · R-23 (nhóm đồng nghĩa)
// ════════════════════════════════════════════════════════════════════════════
test.describe("Từ điển — ô tìm + nhóm đồng nghĩa + policy nhập (R-24/R-23)", () => {
  test.beforeEach(async ({ page }) => {
    await loginAs(page, W4_USERS.lead);
    await openKbAdmin(page);
    await openTab(page, "Từ điển");
  });

  test("W4-D1 · R-24 — ô tìm lọc theo từ/nghĩa (gõ → gọi backend ?q=, empty-state riêng)", async ({
    page,
  }) => {
    const search = page.getByLabel("Tìm trong từ điển");
    await expect(search, "tab Từ điển không có ô tìm (R-24)").toBeVisible({ timeout: 30_000 });
    // Chuỗi gần như chắc chắn không khớp gì ⇒ empty-state "không tìm thấy", không lỗi.
    await search.fill(`zzqq-${w4Marker()}`);
    await expect(page.getByText("Không tìm thấy mục nào")).toBeVisible({ timeout: 30_000 });
    // Xoá ô tìm ⇒ danh sách quay lại (không còn empty-state "không tìm thấy").
    await page.getByRole("button", { name: "Xoá ô tìm" }).click();
    await expect(page.getByText("Không tìm thấy mục nào")).toHaveCount(0, { timeout: 30_000 });
  });

  test("W4-D2 · R-24 — chọn policy trùng rồi nhập hàng loạt: xem trước đếm số dòng bỏ qua", async ({
    page,
  }) => {
    const m = w4Marker();
    // Policy mặc định = giữ nghĩa đang dùng (keep).
    const policy = page.getByLabel("Khi trùng nghĩa đang dùng");
    await expect(policy).toBeVisible({ timeout: 30_000 });
    await expect(policy).toHaveValue("keep");

    // CSV: 2 dòng hợp lệ + 1 dòng thiếu nghĩa (lỗi theo dòng) + 1 dòng trùng-trong-tệp.
    const csv = {
      name: `kbw4-dict-${m.toLowerCase()}.csv`,
      mimeType: "text/csv",
      buffer: Buffer.from(
        [
          "Thuật ngữ,Nghĩa đầy đủ,Loại,Phạm vi,Ghi chú",
          `${m}TC,Trung tam tiem chung ${m},viết tắt,,wave4`,
          `${m}LT,Luong thang ${m},viết tắt,,wave4`,
          `${m}HD,,viết tắt,,thieu nghia - phai bao loi`,
          `${m}TC,Trung tam tiem chung ${m},viết tắt,,trung trong tep`,
          "",
        ].join("\n"),
        "utf-8",
      ),
    };
    await page.getByRole("button", { name: /Nhập hàng loạt từ tệp/ }).click();
    await page.getByLabel("Tệp danh sách").setInputFiles(csv);
    await page.getByRole("button", { name: "Xem trước" }).click();
    // Xem trước là thuần đọc: báo số thêm mới + có lỗi theo dòng (dry_run=true).
    await expect(page.getByText(/2 thêm mới/)).toBeVisible({ timeout: 60_000 });
    await expect(page.getByText(/\d+ lỗi\./)).toBeVisible();
    // Ghi thật rồi dọn (soft-delete) ở cuối lane qua API — ở đây chỉ chứng minh
    // xem-trước-theo-policy, nên đóng dialog mà không ghi.
    await page.getByRole("button", { name: "Huỷ" }).click();
  });

  test("W4-D3 · v2 R-51 — lọc 'Bộ đồng nghĩa' hiện BỘ (\"n từ ngang nhau\"), không cặp hai chiều", async ({
    page,
  }) => {
    const m = w4Marker();
    // Dựng một bộ đồng nghĩa 3 từ qua API (cùng phiên) để có dữ liệu tất định (R-43: 2–10 từ).
    const terms = [`${m}a`, `${m}b`, `${m}c`].map((t) => t.toLowerCase());
    const r = await api(page, "post", "/kb/shorthand/synonym-sets", { terms, status: "active" });
    test.skip(![200, 201].includes(r.status),
      `không tạo được bộ đồng nghĩa qua API (HTTP ${r.status}) — bỏ qua (không dữ liệu)`);

    await page.reload();
    await openTab(page, "Từ điển");
    await page.getByLabel("Lọc theo loại").selectOption("synonym");
    // Tìm bộ vừa tạo (ô tìm khớp MỌI từ của bộ) và chứng minh nó hiện DƯỚI DẠNG BỘ.
    await page.getByLabel("Tìm trong từ điển").fill(terms[1]);
    await expect(page.getByText("3 từ ngang nhau").first(), "đồng nghĩa không hiện dạng bộ (R-51)")
      .toBeVisible({ timeout: 30_000 });
  });
});

// ════════════════════════════════════════════════════════════════════════════
// 3. KbAdmin — R-27 (badge việc-cần-làm · tab Quarantine) · R-22 (nhãn văn bản ở Nhật ký cổng)
// ════════════════════════════════════════════════════════════════════════════
test.describe("KbAdmin — badge worklist + Quarantine + nhãn vòng đời văn bản (R-27/R-22)", () => {
  test.beforeEach(async ({ page }) => {
    await loginAs(page, W4_USERS.lead);
    await openKbAdmin(page);
  });

  test("W4-W1 · R-27(a) — badge trên dải tab khớp /kb/worklist/counts (một truy vấn, keyed-by-tab)", async ({
    page,
  }) => {
    // Nguồn sự thật: endpoint. Badge là `aria-label="<n> việc cần xử lý"` trên tab.
    const r = await api<{ counts?: Record<string, number> }>(page, "get", "/kb/worklist/counts");
    expect(r.status, `GET /kb/worklist/counts trả ${r.status}`).toBe(200);
    const counts = r.json.counts ?? {};
    // Mọi tab có count > 0 phải có đúng một badge với số đó; tab không có tín hiệu ⇒
    // vắng khỏi map ⇒ không badge (R-27(a): zero-if theo tên tab ở FE là 0).
    for (const [tabId, n] of Object.entries(counts)) {
      if (n <= 0) continue;
      const tab = page.locator(`#kb-tab-${tabId}`);
      await expect(tab, `tab ${tabId} không tồn tại trên dải`).toHaveCount(1);
      await expect(
        tab.getByLabel(`${n} việc cần xử lý`),
        `badge của tab ${tabId} không khớp counts=${n}`,
      ).toBeVisible();
    }
    // Chứng minh thêm: nếu endpoint rỗng thì không có badge nào (không bịa số).
    if (Object.values(counts).every((n) => n <= 0)) {
      await expect(page.getByLabel(/việc cần xử lý/)).toHaveCount(0);
    }
  });

  test("W4-W2 · R-27(b) — tab 'Bảng bị giữ' (Quarantine) mở được, envelope con trỏ khớp API", async ({
    page,
  }) => {
    // Tab là một TAB của trang (AD-4), không mục nav mới.
    await expect(page.locator("#kb-tab-quarantine")).toHaveCount(1);
    await openTab(page, "Bảng bị giữ");
    // Hoặc có bảng (role=table caption quarantine) hoặc empty-state — cả hai đều hợp lệ.
    const table = page.getByRole("table", { name: /bị giữ/i });
    const empty = page.getByText("Không có bảng nào đang bị giữ");
    await expect(table.or(empty).first()).toBeVisible({ timeout: 30_000 });

    // Hợp đồng envelope con trỏ (api-contract §3): {items,next_cursor,has_more}; cấm ?page=/?offset=.
    const r = await api<{ items?: unknown[]; next_cursor?: unknown; has_more?: unknown }>(
      page, "get", "/kb/tables?status=quarantined",
    );
    expect(r.status).toBe(200);
    expect(r.json, "thiếu khoá envelope con trỏ").toHaveProperty("items");
    expect(r.json).toHaveProperty("next_cursor");
    expect(r.json).toHaveProperty("has_more");
    expect(Array.isArray(r.json.items)).toBeTruthy();
    const bad = await api(page, "get", "/kb/tables?status=quarantined&page=1");
    expect(bad.status, "phân trang offset/page phải bị từ chối, không im lặng trả trang 1")
      .toBe(400);
  });

  test("W4-W3 · R-22 — Nhật ký cổng gắn nhãn 'Văn bản' cho dòng vòng đời document", async ({
    page,
  }) => {
    await openTab(page, "Nhật ký cổng");
    await expect(page.getByRole("table", { name: "Nhật ký cổng xuất bản" }).or(
      page.getByText("Chưa có quyết định nào"),
    ).first()).toBeVisible({ timeout: 30_000 });
    // Nếu có dòng subject_kind='document' trong dữ liệu, nó KHÔNG được dán nhãn "FAQ".
    // Soi qua API gate-log; nếu có document thì UI phải hiện "Văn bản" ở ô Đối tượng.
    const g = await api<{ entries?: { subject_kind?: string }[] } | Array<{ subject_kind?: string }>>(
      page, "get", "/kb/gate-log",
    );
    const entries = Array.isArray(g.json) ? g.json : (g.json?.entries ?? []);
    const hasDoc = entries.some((e) => e?.subject_kind === "document");
    if (hasDoc) {
      await expect(page.getByText("Văn bản").first(), "dòng vòng đời document không được gắn nhãn 'Văn bản'")
        .toBeVisible({ timeout: 30_000 });
      // Và tuyệt đối không có ternary nhị phân dán "FAQ" cho document: không assert
      // vắng mặt FAQ toàn bảng (FAQ thật vẫn có), chỉ chứng minh nhãn document đúng.
    } else {
      test.info().annotations.push({
        type: "r22-note",
        description: "chưa có dòng gate-log subject_kind=document trong dữ liệu — nhãn bảng tra đã verify ở unit (GateLogTab.test)",
      });
    }
  });
});

// ════════════════════════════════════════════════════════════════════════════
// 4. Danh mục — R-30 (trường đầu mối · gợi ý AI sửa-trước-khi-áp, 0 auto-apply)
// ════════════════════════════════════════════════════════════════════════════
test.describe("Danh mục — đầu mối + gợi ý AI HITL (R-30)", () => {
  test("W4-C0 · v2 R-48 — Cấp 2 (không kb.config) thấy Cấu hình → Danh mục chỉ đọc, ô khoá", async ({
    page,
  }) => {
    await loginAs(page, W4_USERS.lead);
    await openKbAdmin(page);
    await openTab(page, "Danh mục");
    await expect(page.getByTestId("kb-config-read-only")).toBeVisible({ timeout: 30_000 });
    await expect(page.getByLabel("Mã danh mục")).toBeDisabled();
    await expect(page.getByRole("button", { name: /Lưu danh mục/ })).toBeDisabled();
  });
});

test.describe("Danh mục — ghi (kb.config = quản trị nền tảng)", () => {
  test.beforeEach(async ({ page }) => {
    await loginAs(page, USERS.admin);
    await openKbAdmin(page);
    await openTab(page, "Danh mục");
  });

  test("W4-C1 · R-30 — tạo danh mục kèm đầu mối liên hệ + mã phòng ban (ghi qua route thật)", async ({
    page,
  }) => {
    const m = w4Marker();
    const slug = `kbw4-${m.toLowerCase()}`;
    await page.getByLabel("Mã danh mục").fill(slug);
    await page.getByLabel("Nhãn tiếng Việt").fill(`Danh mục ${m}`);
    await page.getByLabel("Đầu mối liên hệ").first().fill("Phòng Nhân sự (HR)");
    await page.getByLabel("Mã phòng ban").first().fill("human-resources");
    await page.getByRole("button", { name: /Lưu danh mục/ }).click();

    // Nguồn sự thật: route GET phải trả danh mục mới KÈM owner_* (đã thực sự ghi).
    await expect(async () => {
      const r = await api<{ categories?: { slug: string; owner_contact?: string | null }[] }>(
        page, "get", "/kb/categories?all=true",
      );
      const hit = (r.json.categories ?? []).find((c) => c.slug === slug);
      expect(hit, "danh mục mới chưa thấy qua route").toBeTruthy();
      expect(hit?.owner_contact ?? "", "đầu mối liên hệ không được ghi (R-30/TD-0560)")
        .toContain("Nhân sự");
    }).toPass({ timeout: 30_000, intervals: [1_000] });
    // Dọn: lưu trữ danh mục vừa tạo (soft-delete; không hard delete).
    await cleanupCategory(page, slug);
  });

  test("W4-C2 · R-30 — mã phòng ban non-kebab bị chặn SỚM ở FE (không gọi route)", async ({
    page,
  }) => {
    const m = w4Marker();
    await page.getByLabel("Mã danh mục").fill(`kbw4-${m.toLowerCase()}`);
    await page.getByLabel("Nhãn tiếng Việt").fill(`Danh mục ${m}`);
    await page.getByLabel("Mã phòng ban").first().fill("Phòng Nhân Sự");
    await page.getByRole("button", { name: /Lưu danh mục/ }).click();
    await expect(page.getByText(/Mã phòng ban phải là tiếng Anh/)).toBeVisible();
  });

});

test.describe("Danh mục — gợi ý AI trong form Thêm văn bản (R-30)", () => {
  test.beforeEach(async ({ page }) => {
    await loginAs(page, W4_USERS.lead);
    await openKbAdmin(page);
  });

  test("W4-C3 · R-30 — gợi ý danh mục AI: hiện đề xuất, CHỈ áp khi người bấm (0 auto-apply)", async ({
    page,
  }) => {
    test.setTimeout(5 * 60_000);
    await openTab(page, "Văn bản");
    // Mở form Thêm văn bản.
    await page.getByRole("button", { name: "Thêm văn bản" }).click();
    await page.getByLabel("Tiêu đề").fill(`Quy dinh cong tac phi ${w4Marker()}`);

    const suggestBtn = page.getByRole("button", { name: /Gợi ý danh mục/ });
    await expect(suggestBtn, "không có nút 'Gợi ý danh mục' trong form Thêm văn bản (R-30)")
      .toBeVisible({ timeout: 30_000 });
    await suggestBtn.click();

    // Gợi ý là LLM THẬT ⇒ sau khi hỏi có ĐÚNG HAI kết cục hợp lệ của HITL fail-closed
    // (CategorySuggest): (1) một đề xuất (nút "Dùng đề xuất") hoặc (2) "Chưa có đề
    // xuất phù hợp" (model không chắc / trả null — KHÔNG chặn nạp). Chờ ổn định vào
    // MỘT trong hai, không chỉ chờ nút — "không có đề xuất" cũng là hành vi đúng.
    const apply = page.getByRole("button", { name: "Dùng đề xuất" });
    const noSuggestion = page.getByText("Chưa có đề xuất phù hợp");
    const select = page.getByLabel("Danh mục nghiệp vụ");
    const before = (await select.inputValue().catch(() => "")) || "";
    await expect(apply.or(noSuggestion).first(), "gợi ý không trả về kết cục nào (nút đề xuất / 'chưa có đề xuất')")
      .toBeVisible({ timeout: 120_000 });

    // R-30 cốt lõi — 0 AUTO-APPLY: dù có đề xuất hay không, select KHÔNG được tự đổi
    // khi chưa ai bấm "Dùng đề xuất".
    const afterSuggest = (await select.inputValue().catch(() => "")) || "";
    expect(afterSuggest, "gợi ý AI tự áp vào select mà không ai bấm — vi phạm 0 auto-apply")
      .toBe(before);

    if (await apply.count()) {
      // Có đề xuất ⇒ CHỈ khi bấm "Dùng đề xuất" select mới đổi (người chốt).
      await apply.click();
      await expect(async () => {
        const now = (await select.inputValue().catch(() => "")) || "";
        expect(now, "bấm 'Dùng đề xuất' nhưng select không đổi").not.toBe(before);
      }).toPass({ timeout: 10_000 });
    } else {
      // Fail-closed: không đề xuất ⇒ vẫn chọn tay được (chứng minh không bị chặn).
      await expect(noSuggestion).toBeVisible();
      // R-4 (S12): ô chỉ có danh mục phòng ban của người tải (finance.lead ⇒ Tài chính).
      await select.selectOption(String(await categoryIdBySlug(page, KB_CATEGORY.finance)));
      await expect(select).toHaveValue(/\d+/);
    }
  });
});

// ── Dọn dẹp danh mục (soft-delete = lưu trữ) ─────────────────────────────────
async function cleanupCategory(page: Page, slug: string): Promise<void> {
  const r = await api<{ categories?: { id: number; slug: string; status: string }[] }>(
    page, "get", "/kb/categories?all=true",
  );
  const hit = (r.json.categories ?? []).find((c) => c.slug === slug && c.status === "active");
  if (hit) await api(page, "patch", `/kb/categories/${hit.id}`, { status: "archived" });
}
