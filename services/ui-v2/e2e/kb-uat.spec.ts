/**
 * Lane `kb-uat` — phần TỰ ĐỘNG HOÁ ĐƯỢC của bộ nghiệm thu nghiệp vụ
 * `docs/guides/kb-uat-pack.html` (spec kb-faq-admin-restore **T-13**: R-11, kèm R-8 · R-9 · R-10).
 *
 * Chạy trên CLUSTER SỐNG `kind-agentos` QUA INGRESS `https://agentos.test:8443`, phiên cookie
 * BFF thật (ADR-0068), Temporal + MinIO + model thật — KHÔNG `uvicorn`/test client, KHÔNG mock
 * (rules §5.8). Đăng nhập bằng đúng ba vai HR của chuỗi duyệt trên realm seed
 * (`infra/keycloak/realm-export.json`: hr.operator → bước 1 · hr.lead → bước 2 · hr.approver →
 * bước 3, mật khẩu dev `demo`) — MỘT lần mỗi vai ở `kb-uat-hr.setup.ts`, sau đó dùng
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
import { expect, test, type Page } from "@playwright/test";
import {
  api, askAndWait, CITATION_OPEN_ORIGINAL, HR_USERS, INGEST_TIMEOUT, openTab,
  pickAnyScope, pickUploadScope,
} from "./helpers/kb";
import {
  archiveLaneDocs, findDoc, HR_AUTH_STATE, ocrUnavailableReason, scannedPolicyPdf, uatMarker,
  uatQaDoc,
} from "./helpers/kbUat";

/**
 * Hàng chờ của bước đang mở trong tab FAQ. Thu hẹp vào đây là BẮT BUỘC: tab FAQ render
 * thao tác duyệt hai lần (hàng chờ + danh sách FAQ bên dưới) ⇒ locator toàn trang nhập nhằng.
 */
function approvalQueue(page: Page) {
  return page.getByRole("tabpanel", { name: /^Hàng chờ bước/ });
}

/** Một dòng của bảng "Văn bản" theo mốc — ô tìm trước để dòng chắc chắn ở trang đầu. */
async function documentRow(page: Page, m: string) {
  await openTab(page, "Văn bản");
  await page.getByLabel("Tìm văn bản").fill(m);
  return page.getByRole("row").filter({ hasText: m });
}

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
// UAT-10.2 … 10.9 — nạp → FAQ của văn bản → chuỗi 3 bước (R-9) → hỏi đáp → gỡ
// ════════════════════════════════════════════════════════════════════════════
const chain = { m: "", title: "", scope: "", docId: 0, faqId: 0, question: "", edited: "" };

test.describe.serial("Chuỗi HR: nạp → sửa & gửi tiếp → 3 bước → gỡ", () => {
  test.describe("bước 1 · hr.operator", () => {
    test.use({ storageState: HR_AUTH_STATE.operator });

    test("UAT-10.2 · nạp văn bản ⇒ FAQ tự sinh vào bước 1, chưa phát hành", async ({ page }) => {
      chain.m = uatMarker();
      const doc = uatQaDoc(chain.m);
      chain.title = `Quy dinh truc le ${chain.m}`;
      chain.question = doc.question;

      await openTab(page, "Văn bản");
      await page.getByLabel("Tệp văn bản").setInputFiles(doc.file);
      await page.getByLabel("Tiêu đề").fill(chain.title);
      await page.getByLabel("Mã văn bản").fill(`QD-${chain.m}`);
      chain.scope = await pickUploadScope(page);
      await page.getByRole("button", { name: "Tải lên" }).click();
      await expect(page.getByText("Đã xử lý xong — văn bản sẵn dùng."))
        .toBeVisible({ timeout: INGEST_TIMEOUT });

      // FAQ sinh ở activity SAU ingest — bất đồng bộ ⇒ poll qua API, assertion trên UI.
      await expect(async () => {
        const d = await findDoc(page, chain.m);
        expect(d, "văn bản vừa nạp chưa có trong kho").toBeTruthy();
        chain.docId = (d as { id: number }).id;
        const r = await api<{ faq?: { id: number; status: string }[] }>(
          page, "get", `/kb/faq?q=${encodeURIComponent(chain.m)}&limit=10`);
        const hit = (r.json?.faq ?? [])[0];
        expect(hit, "cổng chưa sinh FAQ cho văn bản này").toBeTruthy();
        expect(hit.status, "FAQ tự sinh không được phát hành ngay").not.toBe("published");
        chain.faqId = hit.id;
      }).toPass({ timeout: INGEST_TIMEOUT, intervals: [3_000] });

      await openTab(page, "FAQ");
      await expect(approvalQueue(page).getByRole("button", { name: `Duyệt FAQ #${chain.faqId}` }))
        .toBeVisible({ timeout: 30_000 });
    });

    test("UAT-10.3 · xem FAQ của một văn bản: lọc 'Văn bản nguồn' ra đúng FAQ của nó", async ({ page }) => {
      await openTab(page, "FAQ");
      await page.getByLabel("Văn bản nguồn").fill(chain.m);
      await page.getByRole("listbox", { name: "Kết quả tìm văn bản" })
        .getByRole("option").filter({ hasText: chain.m }).first().click();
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

    test("UAT-10.4 · tab Chuỗi duyệt: cột 'Tách người duyệt' mặc định 'Không yêu cầu'", async ({ page }) => {
      const r = await api<{ stages?: { label: string; sod_mode: string; status: string }[] }>(
        page, "get", "/kb/approval/stages");
      expect(r.status).toBe(200);
      const active = (r.json?.stages ?? []).filter((s) => s.status === "active");
      expect(active.length, "chuỗi duyệt không có bước nào").toBeGreaterThan(0);
      await openTab(page, "Chuỗi duyệt");
      await expect(page.getByRole("columnheader", { name: "Tách người duyệt" })).toBeVisible();
      for (const stage of active) {
        expect(stage.sod_mode, `bước "${stage.label}" không ở mặc định off (D-5, OQ-1 b)`).toBe("off");
        const row = page.getByRole("row").filter({ hasText: stage.label }).first();
        // Bước dùng chung hiện nhãn; bước riêng hiện bộ chọn — cả hai đều phải nói "Không yêu cầu".
        const select = row.getByLabel(`Quy tắc tách người duyệt ở bước ${stage.label}`);
        if (await select.count()) await expect(select).toHaveValue("off");
        else await expect(row.getByText("Không yêu cầu")).toBeVisible();
      }
    });

    test("UAT-10.5 · R-9 — người ở bước được sửa: Sửa câu hỏi rồi Duyệt (gửi tiếp) thành công", async ({ page }) => {
      await openTab(page, "FAQ");
      const row = approvalQueue(page).getByRole("row")
        .filter({ has: page.getByRole("button", { name: `Duyệt FAQ #${chain.faqId}` }) });
      await expect(row).toHaveCount(1, { timeout: 30_000 });
      await row.getByRole("button", { name: "Sửa", exact: true }).click();

      const dialog = page.getByRole("dialog", { name: `Sửa FAQ #${chain.faqId}` });
      const q = dialog.getByLabel("Câu hỏi");
      await expect(q).toHaveValue(chain.question, { timeout: 30_000 });
      chain.edited = `Truc ngay le theo quy dinh ${chain.m} duoc phu cap bao nhieu?`;
      await q.fill(chain.edited);
      await dialog.getByRole("button", { name: "Lưu", exact: true }).click();
      await expect(dialog).toHaveCount(0, { timeout: 30_000 });

      const after = await api<{ question: string; edited_by: string | null; status: string }>(
        page, "get", `/kb/faq/${chain.faqId}`);
      expect(after.json.question).toBe(chain.edited);
      expect(after.json.edited_by, "lần sửa phải ghi đúng người sửa").toBe(HR_USERS.operator.username);

      // Cùng người vừa sửa bấm Duyệt: với sod_mode=off (mặc định, = v2) phải đi tiếp, không 403.
      const approve = approvalQueue(page).getByRole("button", { name: `Duyệt FAQ #${chain.faqId}` });
      await approve.click();
      // Bị chặn (403) thì dòng ở lại kèm lỗi tại chỗ; rời hàng chờ = quyết định đã ghi.
      await expect(approve).toHaveCount(0, { timeout: 30_000 });
      const queue2 = await api<{ faq?: { id: number }[] }>(
        page, "get", "/kb/approval/queue?stage=lead-review&limit=200");
      expect((queue2.json?.faq ?? []).map((f) => f.id), "FAQ không sang bước 2")
        .toContain(chain.faqId);
    });
  });

  test.describe("bước 2 · hr.lead", () => {
    test.use({ storageState: HR_AUTH_STATE.lead });

    test("UAT-10.6 · Trưởng phòng duyệt từng câu ở bước 2", async ({ page }) => {
      await openTab(page, "FAQ");
      await page.getByRole("tab", { name: /Trưởng phòng HR duyệt từng câu/ }).click();
      const btn = approvalQueue(page).getByRole("button", { name: `Duyệt FAQ #${chain.faqId}` });
      await expect(btn).toBeVisible({ timeout: 30_000 });
      await btn.click();
      await expect(btn).toHaveCount(0, { timeout: 30_000 });
      const r = await api<{ status: string }>(page, "get", `/kb/faq/${chain.faqId}`);
      expect(r.json.status, "chưa qua bước cuối mà đã phát hành").not.toBe("published");
    });
  });

  test.describe("bước 3 · hr.approver", () => {
    test.use({ storageState: HR_AUTH_STATE.approver });

    test("UAT-10.7 · GĐ/PGĐ phát hành theo văn bản ⇒ FAQ phát hành", async ({ page }) => {
      await openTab(page, "FAQ");
      await page.getByRole("tab", { name: /GĐ\/PGĐ HR duyệt & phát hành/ }).click();
      const group = approvalQueue(page).locator("tbody").filter({ hasText: `QD-${chain.m}` });
      const release = group.getByRole("button", { name: /^Phát hành văn bản/ }).first();
      await expect(release).toBeVisible({ timeout: 30_000 });
      await release.click();
      await expect(async () => {
        const r = await api<{ status: string }>(page, "get", `/kb/faq/${chain.faqId}`);
        expect(r.json.status, "sau bước cuối FAQ phải published").toBe("published");
      }).toPass({ timeout: 60_000, intervals: [2_000] });
    });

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
          : `lượt ${turn}: FAQ đã phát hành nhưng không được dùng. reply=${text.slice(0, 300)}`)
          .toMatch(/145[.,]?000/);
        await expect(bubble.getByRole("button", { name: CITATION_OPEN_ORIGINAL }).first(),
          "câu trả lời không có căn cứ (UAT 2.1)").toBeVisible();
      }
    });
  });

  test.describe("gỡ · hr.lead", () => {
    test.use({ storageState: HR_AUTH_STATE.lead });

    test("UAT-10.9 · gỡ văn bản: hộp xác nhận nói trước số FAQ bị rút, gỡ xong FAQ rời câu trả lời", async ({ page }) => {
      const row = await documentRow(page, chain.m);
      await expect(row).toHaveCount(1, { timeout: 30_000 });
      await row.getByRole("button", { name: `Gỡ văn bản: ${chain.title}` }).click();
      const dialog = page.getByRole("dialog", { name: "Gỡ văn bản" });
      await expect(dialog.getByText("Sẽ rút 1 câu hỏi đáp đang phục vụ nhân viên."))
        .toBeVisible({ timeout: 30_000 });
      await dialog.getByRole("button", { name: "Gỡ văn bản", exact: true }).click();
      await expect(dialog.getByText(/Đã thực hiện — rút 1 câu hỏi đáp/)).toBeVisible({ timeout: 30_000 });
      // Nút chữ "Đóng" ở chân hộp (nút ✕ ở góc cũng mang nhãn "Đóng" nhưng không có chữ).
      await dialog.getByText("Đóng", { exact: true }).click();
      await expect(dialog).toHaveCount(0);
      const doc = await api<{ status: string }>(page, "get", `/kb/documents/${chain.docId}`);
      expect(doc.json.status).toBe("archived");
      const faq = await api<{ status: string }>(page, "get", `/kb/faq/${chain.faqId}`);
      expect(faq.json.status, "FAQ của văn bản đã gỡ vẫn đang phục vụ").not.toBe("published");
    });
  });
});

// ════════════════════════════════════════════════════════════════════════════
// UAT-10.10 · QMS — thêm văn bản bằng liên kết QMS, chỉ lưu liên kết
// ════════════════════════════════════════════════════════════════════════════
test.describe("QMS", () => {
  test.use({ storageState: HR_AUTH_STATE.lead });

  test("UAT-10.10 · 'Liên kết QMS' + 'Chỉ lưu liên kết' ⇒ dòng 'Chỉ có liên kết', không thành căn cứ", async ({ page }) => {
    const m = uatMarker();
    await openTab(page, "Văn bản");
    await page.getByRole("radio", { name: /Liên kết QMS/ }).check();
    await page.getByLabel("Liên kết văn bản").fill(`https://qms.example.com/van-ban/${m.toLowerCase()}.pdf`);
    await page.getByLabel("Chỉ lưu liên kết, không lấy nội dung").check();
    await page.getByLabel("Tiêu đề").fill(`Lien ket QMS ${m}`);
    await pickUploadScope(page);
    await page.getByRole("button", { name: "Thêm bằng liên kết" }).click();
    const row = await documentRow(page, m);
    await expect(row).toHaveCount(1, { timeout: 60_000 });
    await expect(row.getByText("Chỉ có liên kết")).toBeVisible({ timeout: 30_000 });
  });
});

// ════════════════════════════════════════════════════════════════════════════
// UAT-10.12 / 10.13 · R-8 — "Chờ duyệt OCR": Duyệt ⇒ Sẵn dùng · Bỏ ⇒ Đã gỡ
// ════════════════════════════════════════════════════════════════════════════
test.describe("OCR (R-8)", () => {
  test.use({ storageState: HR_AUTH_STATE.lead });

  test("UAT-10.12/10.13 · bản scan vào 'Chờ duyệt OCR'; Duyệt ⇒ Sẵn dùng, Bỏ ⇒ Đã gỡ", async ({ page, browser }) => {
    const unavailable = ocrUnavailableReason();
    // "Không kiểm được" ≠ "Đạt": test được ghi là SKIPPED kèm lý do, không bao giờ passed.
    test.skip(unavailable !== null, `Không kiểm được (R-8) trên cụm này: ${unavailable}`);
    test.setTimeout(20 * 60_000);

    const docs = [uatMarker(), `${uatMarker()}B`];
    for (const m of docs) {
      await openTab(page, "Văn bản");
      await page.getByLabel("Tệp văn bản").setInputFiles(await scannedPolicyPdf(browser, m));
      await page.getByLabel("Tiêu đề").fill(`Ban scan ${m}`);
      await pickUploadScope(page);
      await page.getByRole("button", { name: "Tải lên" }).click();
      await expect(page.getByRole("alert")).toHaveCount(0, { timeout: 5_000 });
    }
    // OCR (tier vision) chạy trong activity ingest — poll tới kết cục, không chờ mù.
    for (const m of docs) {
      await expect(async () => {
        const d = await findDoc(page, m);
        expect(d?.status, `bản scan ${m} chưa tới hàng chờ OCR`).toBe("ocr_review");
      }).toPass({ timeout: INGEST_TIMEOUT, intervals: [5_000] });
    }

    await openTab(page, "Văn bản");
    await page.getByLabel("Trạng thái").selectOption({ label: "Chờ duyệt OCR" });
    await page.getByLabel("Tìm văn bản").fill(docs[0]);
    const approveRow = page.getByRole("row").filter({ hasText: docs[0] });
    await expect(approveRow.getByText("Chờ duyệt OCR")).toBeVisible({ timeout: 30_000 });
    await approveRow.getByRole("button", { name: `Duyệt văn bản OCR: Ban scan ${docs[0]}` }).click();
    await expect(async () => {
      expect((await findDoc(page, docs[0]))?.status).toBe("ready");
    }).toPass({ timeout: 60_000, intervals: [2_000] });
    // Đã rời hàng chờ OCR trên màn đang lọc.
    await expect(approveRow).toHaveCount(0, { timeout: 30_000 });

    await page.getByLabel("Tìm văn bản").fill(docs[1]);
    const dropRow = page.getByRole("row").filter({ hasText: docs[1] });
    // Vòng đời (UC4): "Từ chối OCR" là trạng thái cuối ⇒ hỏi lại trong hộp thoại.
    await dropRow.getByRole("button", { name: `Từ chối duyệt OCR: Ban scan ${docs[1]}` }).click();
    await page.getByRole("dialog").getByRole("button", { name: "Từ chối OCR", exact: true }).click();
    await expect(async () => {
      expect((await findDoc(page, docs[1]))?.status).toBe("archived");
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
    const after = await api<{ documents?: { id: number; title: string; status: string }[] }>(
      page, "get", "/kb/documents?q=KBUAT&limit=200");
    const live = (after.json?.documents ?? [])
      .filter((d) => d.title.includes("KBUAT") && d.status !== "archived");
    expect(live, `còn văn bản lane chưa gỡ: ${JSON.stringify(live)}`).toHaveLength(0);
  });
});
