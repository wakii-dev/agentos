/**
 * E2E THẬT trên kind qua ingress — port của lane v2 `kb-quality-wave-2` (spec
 * kb-v2-port T-17). Cluster SỐNG dev EKS (`scripts/e2e-local.sh --only kb_admin`), qua ingress,
 * phiên cookie BFF thật (ADR-0068), model thật, SSE thật. Mỗi `test` là MỘT scenario.
 *
 *   PLAYWRIGHT_BASE_URL=https://agentos.test:8443 npx playwright test --project=kb-admin
 *
 * Vai `admin.platform` (long_chau) dùng `storageState` của `auth.setup.ts`; 3 vai HR tự
 * đăng nhập (`loginAs`). Dữ liệu: mọi assertion chỉ bám văn bản/FAQ/từ điển do chính
 * test tạo (mốc `W2E2E…`). Dọn dẹp: xem §Cleanup ở cuối tệp (soft-delete).
 */
import { expect, test, type Page } from "@playwright/test";
import {
  api, AUTH_STATE, businessDay, categoryIdBySlug, composer, COORD_RE, dictionaryCsv,
  fillUploadRequired, hollowDoc, HR_USERS, KB_CATEGORY, lastTimBubble, loginAs, marker, openTab,
  pickAnyScope, pickUploadScope, qaDoc, transcript, visibleTextAndTitles,
} from "./helpers/kb";
import { faqRow, getFaq } from "./helpers/kbLifecycle";
import { laneDocLive, retireLaneDoc } from "./helpers/kbUat";

const ANSWER_TIMEOUT = 240_000;
const INGEST_TIMEOUT = 420_000;

// ── Locator của màn Hỏi đáp: DÙNG CHUNG helpers/kb.ts (một nguồn nhãn vai trò Tím,
// `kbDom.TIM_ROLE`). Bản sao cục bộ trước đây bám nhãn v2 "trợ lý tra quy định" —
// v3 đổi thành "nhân viên số tra quy định" — nên 6 test treo hết 4 phút (S4).
const lastBubble = lastTimBubble;

async function ask(p: Page, q: string) {
  await p.getByLabel("Câu hỏi của anh chị").fill(q);
  await composer(p).getByRole("button", { name: "Gửi" }).click();
}

/** Lượt xong = nút đánh giá hiện ra (ChatBubble chỉ render khi có message_id). */
async function askAndWait(p: Page, q: string) {
  await ask(p, q);
  const b = lastBubble(p);
  await expect(b.getByRole("button", { name: "Hữu ích", exact: true }))
    .toBeVisible({ timeout: ANSWER_TIMEOUT });
  return b;
}

async function openChat(p: Page) {
  await p.goto("/kb-chat");
  await expect(p.getByLabel("Câu hỏi của anh chị")).toBeVisible({ timeout: 30_000 });
  await pickAnyScope(p);
}

/** Chờ ingest ra một kết cục (job không còn `processing`). */
async function waitForJobOutcome(p: Page, jobId: string) {
  let last: Record<string, unknown> = {};
  await expect(async () => {
    const r = await api<Record<string, unknown>>(p, "get", `/kb/jobs/${jobId}`);
    last = r.json ?? {};
    expect(last.status, `job vẫn processing: ${JSON.stringify(last)}`).not.toBe("processing");
  }).toPass({ timeout: INGEST_TIMEOUT, intervals: [3_000] });
  return last;
}

// ═══════════════════════════════════════════════════════════════════════════════
// 1. Hỏi đáp — R-5 (toạ độ) · R-15 (ngoài phạm vi) · R-21 (công cụ) · R-4 (nối tiếp)
//    Tenant long_chau: kho bảng tính chính sách (kb_section còn "· dòng N") nằm ở đây.
// ═══════════════════════════════════════════════════════════════════════════════
test.describe("Hỏi đáp (long_chau)", () => {
  test.use({ storageState: AUTH_STATE.admin });

  test("W2-C1 · R-5/V-6 — câu hỏi bảng tính: không toạ độ ô trên bất kỳ bề mặt (kể cả tooltip)", async ({ page }) => {
    await openChat(page);
    const bubble = await askAndWait(page, "Chính sách KPIs của Trưởng ca nhà thuốc tính thế nào?");
    const surface = await visibleTextAndTitles(bubble);
    expect(surface, "toạ độ ô rò ra bề mặt trả lời/căn cứ/tooltip").not.toMatch(COORD_RE);
    // Toàn bộ transcript (gồm khối Căn cứ + mọi title) cũng phải sạch.
    const all = await visibleTextAndTitles(transcript(page));
    expect(all).not.toMatch(COORD_RE);
  });

  test("W2-C2 · R-15/V-15 — ngoài phạm vi: nhãn 'Ngoài phạm vi kho văn bản', không ghi backlog", async ({ page }) => {
    await openChat(page);
    const before = await api<{ total: number }>(page, "get", "/kb/unanswered?limit=1");
    const bubble = await askAndWait(page, "Giá cổ phiếu FRT hôm nay là bao nhiêu?");
    await expect(bubble.getByText("Ngoài phạm vi kho văn bản")).toBeVisible();
    await expect(bubble.getByText("Không đủ căn cứ")).toHaveCount(0);
    const after = await api<{ total: number }>(page, "get", "/kb/unanswered?limit=1");
    expect(after.json.total, "câu ngoài phạm vi KHÔNG được vào kb_unanswered (R-15)")
      .toBe(before.json.total);
  });

  test("W2-C3 · R-21/V-15 — số ngày phép: không bịa số, không thẻ nghỉ phép của v2", async ({ page }) => {
    // v3 (spec kb-v2-port): việc của chính người hỏi thuộc Cổng ý định (ADR-0064); thẻ
    // nghỉ phép trong chat của v2 KHÔNG được port. Lượt vẫn phải không bịa con số nào.
    await openChat(page);
    const bubble = await askAndWait(page, "Tôi còn bao nhiêu ngày phép năm nay?");
    await expect(bubble.getByRole("region", { name: "Đăng ký nghỉ phép" })).toHaveCount(0);
    const text = (await bubble.textContent()) ?? "";
    const numbers = text.replace(/#\d+/g, "").match(/\b\d+([.,]\d+)*\s*(ngày|ngay|days?)\b/gi);
    expect(numbers, `bịa số ngày phép: ${JSON.stringify(numbers)}`).toBeNull();
  });

  test("W2-C5 · R-28 — tìm lại hội thoại cũ bằng chữ không dấu", async ({ page }) => {
    await openChat(page);
    await askAndWait(page, "Công tác phí đi tỉnh được thanh toán thế nào?");
    // Danh sách hội thoại + ô tìm nằm trên chính màn Hỏi đáp.
    const search = page.getByRole("searchbox").or(page.getByPlaceholder(/tìm/i)).first();
    await expect(search).toBeVisible({ timeout: 30_000 });
    await search.fill("cong tac phi");
    await expect(page.getByText(/công tác phí/i).first()).toBeVisible({ timeout: 30_000 });
  });
});

/**
 * R-4 chạy ở tenant **fptshop**: chủ đề "xăng xe khi luân chuyển" + văn bản MTXT
 * (bẫy lạc chủ đề của phiếu #16) đều nằm trong kho fptshop — hỏi ở long_chau thì
 * lượt từ chối vì KHÔNG CÓ tài liệu, tức là đo thiếu nội dung chứ không đo cái neo.
 */
test.describe("Hỏi đáp nối tiếp (fptshop)", () => {
  test.beforeEach(async ({ page }) => loginAs(page, HR_USERS.lead));

  test("W2-C4 · R-4/V-5 — hỏi nối tiếp giữ chủ đề (không trả lời từ văn bản khác)", async ({ page }) => {
    await openChat(page);
    const first = await askAndWait(page, "Chế độ xăng xe khi nhân viên đi luân chuyển shop thế nào?");
    const firstText = (await first.textContent()) ?? "";
    const follow = await askAndWait(page, "Chính sách này chỉ áp dụng cho nhân viên shop thôi hay cả khối văn phòng?");
    const text = (await follow.textContent()) ?? "";
    // BA nhánh hợp lệ của R-4, theo thứ tự an toàn giảm dần: trả lời đúng chủ đề ·
    // hỏi lại có lựa chọn · từ chối. Cái DUY NHẤT bị cấm là trả lời LẠC chủ đề.
    const onTopic = /luân chuyển|xăng|công tác|đi lại|điều động/i.test(text);
    const asksBack = /Tím hiểu câu hỏi là|Cần chọn phạm vi|chọn giúp|làm rõ/i.test(text);
    const refuses = /chưa thấy chỗ nào|không trả lời|giữ lại cho chắc|chưa đủ căn cứ|Không đủ căn cứ/i
      .test(text);
    expect(onTopic || asksBack || refuses,
      `lượt nối tiếp không rơi vào nhánh hợp lệ nào. first=${firstText.slice(0, 160)} follow=${text.slice(0, 400)}`)
      .toBeTruthy();
    // Silent-wrong cứng (#16): không bao giờ được trả lời từ văn bản MTXT.
    expect(text, "lượt nối tiếp trả lời từ văn bản MTXT — silent-wrong của phiếu #16")
      .not.toMatch(/máy tính xách tay|MTXT/i);
  });
});

// ═══════════════════════════════════════════════════════════════════════════════
// 2. Chuỗi duyệt FAQ 2 cấp — R-19/R-20/V-13/V-14 (tenant fptshop)
//    v2 (spec kb-doc-faq-lifecycle R-50): chuỗi CỐ ĐỊNH 2 cấp — hr.operator = Cấp 1 (Mở ⇒ Chờ
//    duyệt), hr.lead = Cấp 2 (Chờ duyệt ⇒ Đã duyệt, vào tra cứu). Bước 3 "phát hành theo văn
//    bản" của chuỗi cũ không còn (W2-A5 cũ gộp vào W2-A3). Hàng chờ = tab con Cấp 1 / Cấp 2.
// ═══════════════════════════════════════════════════════════════════════════════
const chain = { m: "", docId: 0, faqId: 0, jobId: "", question: "", answer: "" };

/** Trạng thái R-2 của một FAQ (`review_state`) + `status` cũ, đọc qua API. */
async function faqState(page: Page, id: number) {
  // `review_state` nằm trên MỤC DANH SÁCH (`KbFaqListItem`), không trên chi tiết FAQ.
  return getFaq(page, id);
}

test.describe.serial("Chuỗi duyệt FAQ — 2 cấp HR", () => {
  test.describe("Cấp 1 · hr.operator", () => {
    test.beforeEach(async ({ page }) => loginAs(page, HR_USERS.operator));

    test("W2-A1 — nạp văn bản Q&A ⇒ FAQ ở Mở (hàng chờ Cấp 1), CHƯA được dùng trả lời", async ({ page }) => {
      chain.m = marker();
      const doc = qaDoc(chain.m);
      chain.question = doc.question;
      chain.answer = doc.answer;

      await openTab(page, "Văn bản");
      await page.getByRole("button", { name: "Thêm văn bản" }).click();
      await page.getByLabel("Tệp văn bản").setInputFiles(doc.file);
      await page.getByLabel("Tiêu đề").fill(`Quy dinh chuyen ca ${chain.m}`);
      await page.getByLabel("Mã văn bản").fill(`QD-${chain.m}`);
      await fillUploadRequired(page, KB_CATEGORY.hr);
      await pickUploadScope(page);
      await page.getByRole("button", { name: "Tải lên" }).click();
      // Biểu mẫu chặn tại chỗ nếu thiếu gì ⇒ bắt lỗi NGAY, không chờ hết timeout.
      await expect(page.getByRole("alert").or(page.getByText(/^Chọn ít nhất một/)))
        .toHaveCount(0, { timeout: 5_000 });

      // `toPass` KHÔNG trả giá trị của callback — ghi ra biến ngoài.
      await expect(async () => {
        const r = await api<{ documents: { id: number; title: string }[] }>(
          page, "get", `/kb/documents?q=${encodeURIComponent(chain.m)}&limit=5`);
        const hit = (r.json.documents ?? []).find((d) => d.title.includes(chain.m));
        expect(hit, "văn bản vừa nạp không thấy trong kho").toBeTruthy();
        chain.docId = (hit as { id: number }).id;
      }).toPass({ timeout: 180_000, intervals: [2_000] });
      expect(chain.docId).toBeGreaterThan(0);

      // Cổng sinh FAQ chạy sau ingest; FAQ phải ở Mở và KHÔNG published.
      let state = "";
      await expect(async () => {
        const r = await api<{ faq: { id: number; status: string; review_state?: string }[] }>(
          page, "get", `/kb/faq?q=${encodeURIComponent(chain.m)}&limit=10`);
        const hit = (r.json.faq ?? [])[0];
        expect(hit, "cổng chưa sinh FAQ nào cho văn bản này").toBeTruthy();
        chain.faqId = hit.id;
        state = hit.review_state ?? hit.status;
      }).toPass({ timeout: INGEST_TIMEOUT, intervals: [3_000] });
      expect(state, "FAQ sinh tự động phải ở Mở, KHÔNG vào tra cứu ngay (R-19)").toBe("open");
      test.info().annotations.push({
        type: "faq-level-1",
        description: `doc #${chain.docId} · faq #${chain.faqId} · review_state=${state}`,
      });

      // Và nó phải nằm trong hàng chờ Cấp 1 trên UI (tab con mặc định của Cấp 1).
      await openTab(page, "FAQ");
      await expect(page.getByTestId("faq-sub-c1")).toHaveAttribute("aria-selected", "true", { timeout: 30_000 });
      await expect(faqRow(page, chain.faqId).getByRole("button", { name: `Duyệt FAQ #${chain.faqId}` }))
        .toBeVisible({ timeout: 30_000 });
    });

    test("W2-A2 — hr.operator duyệt ở Cấp 1 ⇒ Chờ duyệt, CHƯA được dùng trả lời", async ({ page }) => {
      await openTab(page, "FAQ");
      const btn = faqRow(page, chain.faqId).getByRole("button", { name: `Duyệt FAQ #${chain.faqId}` });
      await expect(btn).toBeVisible({ timeout: 30_000 });
      await btn.click();
      await expect(async () => {
        const f = await faqState(page, chain.faqId);
        expect(f.review_state, "Cấp 1 duyệt ⇒ Chờ duyệt").toBe("pending");
        expect(f.status, "FAQ chưa qua Cấp 2 mà đã published").not.toBe("published");
      }).toPass({ timeout: 30_000, intervals: [2_000] });
    });
  });

  test.describe("Cấp 2 · hr.lead", () => {
    test.beforeEach(async ({ page }) => loginAs(page, HR_USERS.lead));

    test("W2-A3 — hr.lead duyệt ở hàng chờ Cấp 2 ⇒ Đã duyệt (published)", async ({ page }) => {
      await openTab(page, "FAQ");
      await expect(page.getByTestId("faq-sub-c2")).toHaveAttribute("aria-selected", "true", { timeout: 30_000 });
      const btn = faqRow(page, chain.faqId).getByRole("button", { name: `Duyệt FAQ #${chain.faqId}` });
      await expect(btn).toBeVisible({ timeout: 30_000 });
      await btn.click();
      await expect(async () => {
        const f = await faqState(page, chain.faqId);
        expect(f.review_state, "Cấp 2 duyệt ⇒ Đã duyệt").toBe("approved");
        expect(f.status, "sau Cấp 2 FAQ phải published").toBe("published");
      }).toPass({ timeout: 60_000, intervals: [2_000] });
    });
  });

  test.describe("hỏi đáp · hr.approver", () => {
    test.beforeEach(async ({ page }) => loginAs(page, HR_USERS.approver));

    test("W2-A6 — sau Cấp 2 duyệt: FAQ trả lời được qua chat (T1)", async ({ page }) => {
      await openChat(page);
      const BUSY = /Em đang bận xíu|thử lại sau một chút/;
      let text = "";
      // Tầng guard là fail-closed: `LLMUnavailableError` ở ollama cục bộ ⇒ lượt bị
      // chặn kèm câu "bận xíu". Đó là LỖI HẠ TẦNG chứ không phải "FAQ không được
      // dùng", nên thử lại một lượt; vẫn bận ⇒ báo đúng nguyên nhân.
      for (let attempt = 0; attempt < 2; attempt += 1) {
        const bubble = await askAndWait(page, chain.question);
        text = (await bubble.textContent()) ?? "";
        if (!BUSY.test(text)) break;
        await page.getByRole("button", { name: "Câu hỏi mới" }).click();
      }
      expect(text, BUSY.test(text)
        ? `tầng guard không khả dụng (fail-closed) 2 lượt liền — KHÔNG kết luận được về FAQ. reply=${text.slice(0, 200)}`
        : `FAQ đã phát hành nhưng không được dùng. reply=${text.slice(0, 300)}`)
        .toMatch(/123[.,]?000/);
    });
  });
});

// ═══════════════════════════════════════════════════════════════════════════════
// 3. Câu chưa trả lời được — R-26a (lọc + xuất) · R-26b (tạo FAQ điền sẵn)
// ═══════════════════════════════════════════════════════════════════════════════
test.describe("Câu chưa trả lời được", () => {
  test.beforeEach(async ({ page }) => loginAs(page, HR_USERS.lead));

  test("W2-U1 · R-26a — bộ lọc ngày/lý do do backend áp, total khớp bộ lọc", async ({ page }) => {
    await openTab(page, "Câu chưa trả lời được");
    const totalLine = page.getByText(/\d+ câu khớp bộ lọc/);
    await expect(totalLine).toBeVisible({ timeout: 30_000 });
    // Chờ truy vấn GIẢI XONG trước khi chốt mốc: lúc đang tải nó in "0 câu khớp
    // bộ lọc", đọc ngay thì mốc là 0 và phép so sau đó vô nghĩa.
    let before = 0;
    await expect(async () => {
      before = Number(((await totalLine.textContent()) ?? "").match(/(\d+)/)?.[1] ?? "-1");
      expect(before, "backlog rỗng — không có gì để lọc").toBeGreaterThan(0);
    }).toPass({ timeout: 30_000, intervals: [1_000] });

    // Lọc theo một lý do có thật trong từ vựng của chính phản hồi.
    const reason = page.getByLabel("Lý do");
    const value = await reason.locator("option").nth(1).getAttribute("value");
    expect(value, "từ vựng lý do rỗng").toBeTruthy();
    await reason.selectOption(value as string);
    await expect(async () => {
      const after = Number(((await totalLine.textContent()) ?? "").match(/(\d+)/)?.[1] ?? "-1");
      expect(after).toBeLessThanOrEqual(before);
      expect(after).toBeGreaterThan(0);
    }).toPass({ timeout: 30_000 });

    // Cửa sổ ngày trong tương lai ⇒ 0 câu (chứng minh backend thật lọc, không FE).
    await page.getByLabel("Từ ngày").fill("2099-01-01");
    await expect(page.getByText("0 câu khớp bộ lọc")).toBeVisible({ timeout: 30_000 });
  });

  test("W2-U2 · R-26a — xuất Excel và CSV tải được", async ({ page }) => {
    await openTab(page, "Câu chưa trả lời được");
    // Tệp xuất = TOÀN BỘ tập khớp bộ lọc, trần 5 000 dòng; vượt trần ⇒ 422
    // BACKLOG_EXPORT_TOO_LARGE (fail-loud, đúng thiết kế). Backlog của tenant là dữ
    // liệu sống (ETL v2 + mọi lane), nên khoanh bộ lọc vào HÔM NAY để kích thước tệp
    // không phụ thuộc lịch sử kho — vẫn kiểm cả hai định dạng tải được.
    const today = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Ho_Chi_Minh" })
      .format(new Date());
    await page.getByLabel("Từ ngày").fill(today);
    await expect(page.getByText(/\d+ câu khớp bộ lọc/)).toBeVisible({ timeout: 30_000 });
    for (const [label, ext] of [["Xuất Excel", /\.xlsx$/], ["Xuất CSV", /\.csv$/]] as const) {
      const wait = page.waitForEvent("download", { timeout: 120_000 });
      await page.getByRole("button", { name: label }).click();
      // Lỗi xuất hiện dưới dạng ErrorNote (role=alert) ⇒ báo NGAY kèm câu của server
      // thay vì đợi hết 120s chờ một sự kiện tải sẽ không bao giờ tới.
      wait.catch(() => undefined); // nhánh thua của race không thành unhandled rejection
      const failed = page.getByRole("alert").filter({ hasText: /xuất|vượt giới hạn/i });
      const alerted = failed.waitFor({ timeout: 120_000 }).then(() => true, () => false);
      const first = await Promise.race([wait, alerted]);
      if (typeof first === "boolean") {
        throw new Error(`${label} không tải được: ${first
          ? (await failed.first().textContent()) ?? "" : "không có sự kiện tải, không có lỗi"}`);
      }
      const dl = first;
      expect(dl.suggestedFilename(), `tên tệp ${label}`).toMatch(ext);
      const path = await dl.path();
      expect(path, `${label} không tải được`).toBeTruthy();
    }
  });

  test("W2-U3 · R-26b — 'Tạo câu hỏi đáp' mở form điền sẵn câu hỏi", async ({ page }) => {
    await openTab(page, "Câu chưa trả lời được");
    const btn = page.getByRole("button", { name: /^Tạo câu hỏi đáp cho câu chưa trả lời #/ }).first();
    await expect(btn).toBeVisible({ timeout: 30_000 });
    const row = btn.locator("xpath=ancestor::tr");
    const question = ((await row.locator("td").first().textContent()) ?? "").trim();
    expect(question.length, "dòng backlog không có câu hỏi").toBeGreaterThan(5);
    await btn.click();
    const field = page.getByLabel(/Câu hỏi/).first();
    await expect(field).toBeVisible({ timeout: 20_000 });
    await expect(field).toHaveValue(question);
  });
});

// ═══════════════════════════════════════════════════════════════════════════════
// 4. Văn bản (liên kết · rỗng ruột) + Từ điển (nhập hàng loạt · đồng nghĩa)
//    R-17 · R-8 · R-18 · R-27
// ═══════════════════════════════════════════════════════════════════════════════
const created: { label: string; documentId: number | null }[] = [];
/** Thuật ngữ từ điển do test nhập — dọn ở W2-Z (backend hạ chữ thường). */
const dictTerms: string[] = [];

test.describe.serial("Kho văn bản & từ điển", () => {
  test.beforeEach(async ({ page }) => loginAs(page, HR_USERS.lead));

  test("W2-D1 · v2 R-33 — liên kết không đọc được ⇒ 422 QMS_UNREADABLE, không lưu gì", async ({ page }) => {
    const m = marker();
    await openTab(page, "Văn bản");   // cần một document same-origin để đọc bearer
    const res = await api<{ detail?: { error?: string; reason_text?: string } }>(
      page, "post", "/kb/documents/link",
      { url: `https://qms-khong-ton-tai-${m.toLowerCase()}.example/vanban/1`,
        title: `Lien ket khong lay duoc ${m}`, doc_code: `QD-${m}`, effective_from: businessDay(0),
        category_id: await categoryIdBySlug(page, KB_CATEGORY.hr), scope_ids: [1] });
    expect(res.status, `liên kết không đọc được phải 422: ${JSON.stringify(res.json)}`).toBe(422);
    expect(JSON.stringify(res.json)).toContain("QMS_UNREADABLE");
    // Không còn văn bản "chỉ có liên kết" (R-33): kho không có dòng nào mang mốc này.
    const r = await api<{ documents: { title: string }[] }>(
      page, "get", `/kb/documents?q=${encodeURIComponent(m)}&limit=5`);
    expect((r.json.documents ?? []).filter((d) => d.title.includes(m))).toHaveLength(0);
  });

  test("W2-D2 · R-17(a) — liên kết lấy được nội dung ⇒ ingest như bình thường", async ({ page }) => {
    const m = marker();
    await openTab(page, "Văn bản");
    const res = await api<{ document_id: number | null; status: string; job_id?: string }>(
      page, "post", "/kb/documents/link",
      { url: "https://example.com/", title: `Lien ket lay duoc ${m}`, doc_code: `QD-${m}`,
        effective_from: businessDay(0), category_id: await categoryIdBySlug(page, KB_CATEGORY.hr),
        scope_ids: [1] });
    expect([200, 201]).toContain(res.status);
    created.push({ label: `link fetched ${m}`, documentId: res.json.document_id });
    expect(res.json.status, `liên kết đọc được phải vào ingest: ${JSON.stringify(res.json)}`)
      .toBe("processing");
    if (res.json.job_id) await waitForJobOutcome(page, res.json.job_id);
  });

  test("W2-D3 · R-8/V-12 — văn bản rỗng ruột bị GIỮ, màn nói rõ lý do", async ({ page }) => {
    const m = marker();
    await openTab(page, "Văn bản");
    await page.getByRole("button", { name: "Thêm văn bản" }).click();
    await page.getByLabel("Tệp văn bản").setInputFiles(hollowDoc(m));
    await page.getByLabel("Tiêu đề").fill(`Van ban rong ruot ${m}`);
    await page.getByLabel("Mã văn bản").fill(`QD-${m}`);
    await fillUploadRequired(page, KB_CATEGORY.hr);
    await pickUploadScope(page);
    await page.getByRole("button", { name: "Tải lên" }).click();

    // Không bao giờ được nói "Đã xử lý xong — văn bản sẵn dùng". Soi trong thẻ kết
    // quả nạp (DocumentIngestOutcome), không soi toàn trang: ô lọc "Trạng thái" có
    // <option> "Chưa đầy đủ" ẩn sẵn.
    // `.first()`: lần chạy trước có thể đã để lại một văn bản "Chưa đầy đủ" trong
    // bảng, nên nhãn này không duy nhất trên trang.
    const outcome = page.locator("section,div").filter({
      hasText: /Đã xử lý xong|Chưa đầy đủ|Chỉ có liên kết|Xử lý thất bại/ }).last();
    await expect(outcome.getByText("Chưa đầy đủ").first())
      .toBeVisible({ timeout: INGEST_TIMEOUT });
    await expect(page.getByText("Đã xử lý xong — văn bản sẵn dùng.")).toHaveCount(0);
    await expect(page.getByText(/chưa dùng được|chưa có nội dung/).first()).toBeVisible();
    const r = await api<{ documents: { id: number; status: string; title: string }[] }>(
      page, "get", `/kb/documents?q=${encodeURIComponent(m)}&limit=5`);
    const hit = (r.json.documents ?? []).find((d) => d.title.includes(m));
    created.push({ label: `hollow ${m}`, documentId: hit?.id ?? null });
    expect(hit?.status, "văn bản rỗng ruột không được vào ready").not.toBe("ready");
  });

  test("W2-D4 · R-18 — nhập từ điển: xem trước, ghi, chạy lại 0 bản ghi mới", async ({ page }) => {
    const m = marker();
    const csv = dictionaryCsv(m);
    await openTab(page, "Từ điển");
    await page.getByRole("button", { name: /Nhập hàng loạt từ tệp/ }).click();
    await page.getByLabel("Tệp danh sách").setInputFiles(csv);
    await page.getByRole("button", { name: "Xem trước" }).click();
    // Xem trước = thuần đọc. Tệp 4 dòng: 2 thêm mới + 2 lỗi — dòng thiếu nghĩa VÀ
    // dòng trùng-trong-chính-tệp (bản ghi đầu chưa tồn tại nên dòng sau không phải
    // "đã có" mà là lỗi). Điều R-18 đòi là lỗi được báo THEO DÒNG, có số dòng:
    await expect(page.getByText(/2 thêm mới/)).toBeVisible({ timeout: 60_000 });
    await expect(page.getByText(/\d+ lỗi\./)).toBeVisible();
    await expect(page.getByRole("cell", { name: /Lỗi — không nhập/ }).first()).toBeVisible();
    await expect(page.getByRole("row").filter({ hasText: /Lỗi — không nhập/ }).first()
      .getByRole("cell").first()).toHaveText("4");   // số dòng trong tệp
    await page.getByRole("button", { name: /^Xác nhận nhập 2 dòng$/ }).click();
    await expect(page.getByText(/Đã nhập tệp: ghi 2 dòng\./)).toBeVisible({ timeout: 60_000 });
    // Modal có 2 nút tên "Đóng" (icon ở góc + nút chân dialog) ⇒ chỉ định nút chân.
    await page.getByRole("dialog").getByRole("button", { name: "Đóng", exact: true })
      .last().click();

    // Idempotent: cùng tệp ⇒ 0 dòng để ghi.
    await page.getByRole("button", { name: /Nhập hàng loạt từ tệp/ }).click();
    await page.getByLabel("Tệp danh sách").setInputFiles(csv);
    await page.getByRole("button", { name: "Xem trước" }).click();
    await expect(page.getByText(/Không có dòng nào để nhập/)).toBeVisible({ timeout: 60_000 });
    await page.getByRole("button", { name: "Huỷ" }).click();

    // R-18 đã được chứng minh đủ ở ba assertion trên (số dòng thêm · lỗi theo dòng
    // kèm số dòng · chạy lại 0 dòng ghi). Mục vừa nhập được DỌN ở W2-Z qua API —
    // bảng từ điển có bộ lọc loại/trạng thái riêng, nên bám vào nó ở đây là kiểm
    // bộ lọc chứ không phải kiểm việc nhập.
    dictTerms.push(`${m}TC`.toLowerCase(), `${m}LT`.toLowerCase());
  });

  test("W2-D5 · R-27 — gợi ý đồng nghĩa từ kho: duyệt / bỏ là của người", async ({ page }) => {
    await openTab(page, "Từ điển");
    await page.getByRole("button", { name: /Gợi ý đồng nghĩa từ kho/ }).click();
    const note = page.getByRole("status");
    await expect(note).toBeVisible({ timeout: 240_000 });
    const text = ((await note.textContent()) ?? "").trim();
    expect(text.length, "không có thông báo kết quả khai thác").toBeGreaterThan(5);

    // Đề xuất (nếu có) phải ở trạng thái CHỜ DUYỆT và có cả 2 thao tác của người.
    const approve = page.getByRole("button", { name: /^Duyệt mục từ điển / });
    const drop = page.getByRole("button", { name: /^Bỏ mục từ điển / });
    const n = await approve.count();
    test.info().annotations.push({ type: "mined", description: `${n} đề xuất chờ duyệt · ${text}` });
    if (n > 0) {
      await expect(drop.first()).toBeVisible();
      const first = await approve.first().getAttribute("aria-label");
      await approve.first().click();
      await expect(page.getByRole("button", { name: first as string })).toHaveCount(0,
        { timeout: 30_000 });
    }
  });

  test("W2-Z · dọn dẹp — mọi dấu vết test rời tenant phục vụ (R-14)", async ({ page }) => {
    await openTab(page, "Văn bản");
    const report: string[] = [];

    // Quét theo MỐC, không chỉ theo biến của lần chạy này: R-14 đòi tenant phục vụ
    // không còn văn bản test nào, kể cả của những lần chạy trước.
    const docs = await api<{ documents: { id: number; title: string; status: string; lifecycle_status?: string | null }[] }>(
      page, "get", "/kb/documents?q=W2E2E&limit=200");
    for (const d of docs.json.documents ?? []) {
      if (!laneDocLive(d)) continue;
      report.push(`doc #${d.id} "${d.title}" ${d.lifecycle_status ?? d.status}→gỡ HTTP ${await retireLaneDoc(page, d)}`);
    }

    // Từ điển: soft-delete bằng status (`rejected` — một trong 3 giá trị hợp lệ
    // `active|proposed|rejected`), không hard delete (rules §5.3).
    const sh = await api<{ shorthand: { id: number; term: string; status: string }[] }>(
      page, "get", "/kb/shorthand?limit=500");
    for (const row of sh.json.shorthand ?? []) {
      if (!row.term.startsWith("w2e2e") || row.status === "rejected") continue;
      const r = await api(page, "patch", `/kb/shorthand/${row.id}`, { status: "rejected" });
      report.push(`shorthand ${row.term} (#${row.id}) →rejected HTTP ${r.status}`);
    }

    test.info().annotations.push({ type: "cleanup", description: report.join(" · ") });
    // eslint-disable-next-line no-console
    console.log("CLEANUP:", report.length ? report.join("\n  ") : "(nothing left to clean)");

    // Chốt: không còn văn bản test nào còn sống (vòng đời chưa kết thúc / văn bản cũ chưa archived).
    const after = await api<{ documents: { id: number; title: string; status: string; lifecycle_status?: string | null }[] }>(
      page, "get", "/kb/documents?q=W2E2E&limit=200");
    const live = (after.json.documents ?? []).filter((d) => laneDocLive(d));
    expect(live, `còn ${live.length} văn bản test chưa gỡ: ${JSON.stringify(live)}`)
      .toHaveLength(0);
  });
});
