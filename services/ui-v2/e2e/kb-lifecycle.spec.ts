/**
 * Lane `kb-lifecycle` — vòng đời Văn bản & FAQ, chuỗi 2 cấp (spec kb-doc-faq-lifecycle
 * **T-10**: UC1–UC13, R-3, R-4, R-5, R-10b, R-11, R-14, R-15, R-17, R-19, R-20).
 *
 * Chạy trên kind QUA INGRESS (`https://agentos.test:8443`), Portal thật, vai thật:
 * `hr.operator` (Cấp 1 phòng hr) · `hr.lead` (Cấp 2 phòng hr) · `finance.lead` (Cấp 2
 * phòng finance-accounting) · `admin.platform` (quản trị, chỉ xem). Cấp + phòng ban đến từ
 * nhóm `kb/<phòng-ban>/<cấp>` trong token (ADR-0097; `provision-kb-groups.py --apply`).
 *
 *     bash scripts/e2e-local.sh --only kb_lifecycle
 *
 * v2 (R-48..R-50): văn bản là danh sách phẳng + màn chi tiết (`?doc=`), FAQ là tab FAQ nhóm
 * theo văn bản (tab con "Tất cả"); OCR chỉ duyệt ở "Nội dung đã trích"; cảnh báo là chip
 * "Cần xử lý · n" của tab Văn bản; cấu hình nằm trong tab "Cấu hình".
 *
 * Thao tác (duyệt, huỷ, gỡ, sửa, thêm, tải lại, sửa ngày, thay thế, OCR) đi qua UI; API
 * chỉ dùng để poll việc bất đồng bộ (ingest, sinh FAQ, job) và đọc lại bằng chứng (mã gỡ,
 * cờ vượt cổng). Chỉ dùng văn bản TỔNG HỢP mang mốc `KBLC…` (không dữ liệu công ty).
 */
import { expect, test, type Page } from "@playwright/test";
import {
  api, askAndWait, AUTH_STATE, categoryIdBySlug, CITATION_OPEN_ORIGINAL, openTab, pickAnyScope,
} from "./helpers/kb";
import { HR_AUTH_STATE, ocrUnavailableReason, scannedPolicyPdf } from "./helpers/kbUat";
import { KB_MY_PERMISSIONS_TESTID } from "./helpers/kbDom";
import {
  businessDay, docByTitle, faqRow, faqsOf, getDoc, getFaq, lcDoc, lcMarker, openDocDetail,
  openDocFaqs, openDocRow, pageAs, runDailyJob, uploadDoc, waitDoc, waitFaqs, type LcFaq,
  type UploadFile,
} from "./helpers/kbLifecycle";

const HR = "human-resources";
const FIN = "finance-accounting";
const S = {
  m: "", a: 0, aFaq: 0, b: 0, c: 0, d: 0, e: 0, f: 0, fFaq: 0,
  title: (k: string) => `${S.m}-${k}`,
};
const only = (rows: LcFaq[]) => rows.filter((f) => !["rejected", "retracted"].includes(f.status));

test.describe.configure({ mode: "serial" });

test.beforeAll(() => { S.m = lcMarker(); });

test("Quyền của tôi: cấp + phòng ban đọc từ token (ADR-0097)", async ({ browser }) => {
  const cases: [string, RegExp][] = [
    [HR_AUTH_STATE.operator, /hr\s·\sNhân viên soạn \(Cấp 1\)/],
    [HR_AUTH_STATE.lead, /hr\s·\sTrưởng bộ phận \(Cấp 2\)/],
    [AUTH_STATE.lead, /finance-accounting\s·\sTrưởng bộ phận \(Cấp 2\)/],
  ];
  for (const [state, level] of cases) {
    const page = await pageAs(browser, state);
    await openTab(page, "Văn bản");
    const card = page.getByTestId(KB_MY_PERMISSIONS_TESTID);
    await expect(card).toContainText(level, { timeout: 30_000 });
    await page.context().close();
  }
});

test("UC1 · văn bản text hiệu lực → AI FAQ Mở → Cấp 1 duyệt → Cấp 2 duyệt → tra cứu → chatbot; R-17 409", async ({ browser }) => {
  const op = await pageAs(browser, HR_AUTH_STATE.operator);
  const lead = await pageAs(browser, HR_AUTH_STATE.lead);
  const doc = lcDoc(S.title("A"), 77000);
  S.a = await uploadDoc(op, { file: doc.file, title: S.title("A"), docCode: `QD-${S.m}-A`,
    categorySlug: HR, from: businessDay(0) });
  const faqs = await waitFaqs(op, S.a, (r) => only(r).length > 0, "AI chưa sinh FAQ cho A");
  const first = only(faqs)[0];
  S.aFaq = first.id;
  expect(first.review_state, "FAQ AI mới phải ở Mở").toBe("open");
  expect(first.origin_kind).toBe("AI");
  const docA = await getDoc(op, S.a);
  expect(docA.lifecycle_status).toBe("effective");
  expect(docA.serving, "chưa có FAQ Đã duyệt ⇒ chưa tra cứu (R-5 §3.1)").toBe(false);

  // Cấp 2 mở tab FAQ TRƯỚC khi Cấp 1 duyệt ⇒ phiên của Cấp 2 đang xem bản cũ (R-17).
  await openDocFaqs(lead, S.title("A"), S.a);
  await expect(faqRow(lead, S.aFaq).getByRole("button", { name: `Duyệt thẳng FAQ #${S.aFaq}` }))
    .toBeVisible({ timeout: 30_000 });

  const opRow = await openDocRow(op, S.title("A"), S.a);
  await expect(op.getByTestId(`doc-status-${S.a}`).getByText("Chưa tra cứu")).toBeVisible();
  await expect(opRow).toBeVisible();
  await openDocFaqs(op, S.title("A"), S.a);
  await faqRow(op, S.aFaq).getByRole("button", { name: `Duyệt FAQ #${S.aFaq}` }).click();
  await expect(async () => expect((await getFaq(op, S.aFaq)).review_state).toBe("pending"))
    .toPass({ timeout: 30_000 });

  // Bản cũ trên màn Cấp 2 ⇒ 409 "Đã được … xử lý lúc …", không ghi đè.
  await faqRow(lead, S.aFaq).getByRole("button", { name: `Duyệt thẳng FAQ #${S.aFaq}` }).click();
  await expect(faqRow(lead, S.aFaq).getByRole("alert")).toContainText(/Đã được .+ xử lý/, { timeout: 30_000 });
  expect((await getFaq(lead, S.aFaq)).review_state, "409 không được đổi trạng thái").toBe("pending");

  await openDocFaqs(lead, S.title("A"), S.a);
  await faqRow(lead, S.aFaq).getByRole("button", { name: `Duyệt FAQ #${S.aFaq}` }).click();
  await expect(async () => expect((await getFaq(lead, S.aFaq)).review_state).toBe("approved"))
    .toPass({ timeout: 30_000 });
  await waitDoc(lead, S.a, (d) => d.serving, "A phải vào tra cứu khi mọi FAQ Đã duyệt");
  // v2 R-49: "● Đang tra cứu" và "n FAQ" là 2 dòng riêng của cột Trạng thái.
  await openDocRow(lead, S.title("A"), S.a);
  const status = lead.getByTestId(`doc-status-${S.a}`);
  await expect(status.getByText("● Đang tra cứu")).toBeVisible({ timeout: 30_000 });
  await expect(status.getByText("1 FAQ", { exact: true })).toBeVisible();

  // Chatbot trả lời từ FAQ vừa duyệt, có căn cứ.
  await lead.goto("/kb-chat");
  await expect(lead.getByLabel("Câu hỏi của anh chị")).toBeVisible({ timeout: 30_000 });
  await pickAnyScope(lead);
  const bubble = await askAndWait(lead, doc.question);
  expect((await bubble.textContent()) ?? "", "chatbot không dùng FAQ đã duyệt của A").toMatch(/77[.,]?000/);
  await expect(bubble.getByRole("button", { name: CITATION_OPEN_ORIGINAL }).first()).toBeVisible();
  await op.context().close();
  await lead.context().close();
});

test("UC2 · ngày hiệu lực tương lai: Chờ hiệu lực, FAQ duyệt xong vẫn chưa tra cứu", async ({ browser }) => {
  const op = await pageAs(browser, HR_AUTH_STATE.operator);
  const doc = lcDoc(S.title("B"), 55000);
  S.b = await uploadDoc(op, { file: doc.file, title: S.title("B"), docCode: `QD-${S.m}-B`,
    categorySlug: HR, from: businessDay(5) });
  const faqs = only(await waitFaqs(op, S.b, (r) => only(r).length > 0, "AI chưa sinh FAQ cho B"));
  expect((await getDoc(op, S.b)).lifecycle_status).toBe("pending_effective");
  await op.context().close();

  const lead = await pageAs(browser, HR_AUTH_STATE.lead);
  await openDocRow(lead, S.title("B"), S.b);
  await expect(lead.getByTestId(`doc-status-${S.b}`).getByText("Chờ hiệu lực")).toBeVisible();
  await openDocFaqs(lead, S.title("B"), S.b);
  for (const f of faqs) {
    // Cấp 2 duyệt thay ở Mở (D-4 skip-ahead) ⇒ vào thẳng Đã duyệt.
    await faqRow(lead, f.id).getByRole("button", { name: `Duyệt thẳng FAQ #${f.id}` }).click();
    await expect(async () => expect((await getFaq(lead, f.id)).review_state).toBe("approved"))
      .toPass({ timeout: 30_000 });
  }
  const b = await getDoc(lead, S.b);
  expect(b.serving, "Chờ hiệu lực ⇒ chưa tra cứu dù FAQ đã duyệt (R-5)").toBe(false);
  await lead.context().close();
});

test("UC13 · thêm lẻ: Cấp 1 → Chờ duyệt, Cấp 2 → Đã duyệt; R-7 huỷ có mã lý do", async ({ browser }) => {
  const addFaq = async (page: Page, question: string, answer: string) => {
    const actions = await openDocDetail(page, S.b);
    await actions.getByRole("button", { name: `Thêm FAQ vào văn bản: ${S.title("B")}` }).click();
    const dialog = page.getByRole("dialog", { name: "Thêm FAQ", exact: true });
    await expect(dialog.getByLabel("Văn bản gốc", { exact: true })).toHaveValue(String(S.b), { timeout: 30_000 });
    await dialog.getByLabel("Câu hỏi", { exact: true }).fill(question);
    await dialog.getByLabel("Câu trả lời", { exact: true }).fill(answer);
    await dialog.getByRole("button", { name: "Lưu" }).click();
    // Cùng đáp án với FAQ sẵn có ⇒ "Nghi trùng" chỉ cảnh báo, không chặn lưu (R-9, R-22).
    const added = page.getByRole("dialog", { name: "Đã thêm FAQ" });
    await expect(dialog).toBeHidden({ timeout: 30_000 });
    if (await added.count()) {
      await expect(added).toContainText("Nghi trùng");
      await added.getByRole("button", { name: "Đóng" }).last().click();
    }
  };
  const doc = lcDoc(S.title("B"), 55000);
  const op = await pageAs(browser, HR_AUTH_STATE.operator);
  await addFaq(op, `Muc phu cap ca ${S.title("B")} la bao nhieu tien?`, doc.answer);
  await op.context().close();
  const lead = await pageAs(browser, HR_AUTH_STATE.lead);
  await addFaq(lead, `Moi ca theo ${S.title("B")} duoc bao nhieu?`, doc.answer);

  const rows = only(await faqsOf(lead, S.b));
  const byAuthor = rows.find((f) => f.origin_kind === "MANUAL_AUTHOR");
  const byLead = rows.find((f) => f.origin_kind === "MANUAL_LEAD");
  expect(byAuthor?.review_state, "Cấp 1 thêm ⇒ Chờ duyệt (R-9)").toBe("pending");
  expect(byLead?.review_state, "Cấp 2 thêm ⇒ Đã duyệt (R-9)").toBe("approved");

  // Cấp 2 huỷ FAQ Cấp 1 vừa thêm: bắt buộc mã lý do; KHAC bắt buộc ghi chú.
  await openDocFaqs(lead, S.title("B"), S.b);
  await faqRow(lead, byAuthor!.id).getByRole("button", { name: `Huỷ FAQ #${byAuthor!.id}` }).click();
  const dialog = lead.getByRole("dialog");
  const confirm = dialog.getByRole("button", { name: "Huỷ FAQ" });
  await expect(confirm).toBeDisabled();
  await dialog.getByLabel(/Mã lý do huỷ/).selectOption("KHAC");
  await expect(confirm).toBeDisabled();
  await dialog.getByLabel(/Ghi chú/).fill("E2E: trùng ý với FAQ khác của văn bản");
  await confirm.click();
  await expect(dialog).toBeHidden({ timeout: 30_000 });
  const cancelled = await getFaq(lead, byAuthor!.id);
  expect(cancelled.review_state).toBe("cancelled");
  expect(cancelled.cancel_reason_code).toBe("KHAC");
  await lead.context().close();
});

test("UC6 · tải lại tệp: xem trước 'Sẽ gỡ N FAQ, trong đó M thủ công' → xác nhận → FAQ mới", async ({ browser }) => {
  // Tải lại file là việc của Cấp 2 (rule_reupload): Cấp 1 không có nút.
  const author = await pageAs(browser, HR_AUTH_STATE.operator);
  const authorActions = await openDocDetail(author, S.b);
  await expect(authorActions.getByRole("button", { name: `Tải lại tệp: ${S.title("B")}` })).toHaveCount(0);
  await author.context().close();
  const op = await pageAs(browser, HR_AUTH_STATE.lead);
  const before = (await faqsOf(op, S.b)).filter((f) => ["candidate", "published"].includes(f.status));
  const manual = before.filter((f) => (f.origin_kind ?? "").startsWith("MANUAL")).length;
  const actions = await openDocDetail(op, S.b);
  await actions.getByRole("button", { name: `Tải lại tệp: ${S.title("B")}` }).click();
  const dialog = op.getByRole("dialog", { name: "Tải lại tệp văn bản" });
  await dialog.getByRole("button", { name: "Xem trước ảnh hưởng" }).click();
  await expect(dialog.getByRole("status")).toContainText(
    new RegExp(`${before.length} FAQ.*${manual} FAQ thêm thủ công`), { timeout: 30_000 });
  await dialog.getByLabel("Tệp mới").setInputFiles(lcDoc(S.title("B"), 66000).file);
  await dialog.getByRole("button", { name: "Xác nhận tải lại" }).click();
  await waitFaqs(op, S.b, (r) => r.some((f) => f.status === "candidate" && f.answer.includes("66000")),
    "FAQ của tệp mới chưa sinh");
  const after = await faqsOf(op, S.b);
  for (const old of before) {
    const now = after.find((f) => f.id === old.id);
    expect(now?.removal_code, `FAQ #${old.id} phải gỡ CLEAR_TAI_LAI_FILE`).toBe("CLEAR_TAI_LAI_FILE");
  }
  await op.context().close();
});

test("UC11 · sửa ngày: về hôm nay ⇒ Hiệu lực + tra cứu; dời sang tương lai ⇒ rời tra cứu", async ({ browser }) => {
  const lead = await pageAs(browser, HR_AUTH_STATE.lead);
  const editDates = async (from: string, leaves: boolean) => {
    const actions = await openDocDetail(lead, S.b);
    await actions.getByRole("button", { name: `Sửa ngày hiệu lực: ${S.title("B")}` }).click();
    const dialog = lead.getByRole("dialog", { name: "Sửa ngày hiệu lực" });
    await dialog.getByLabel("Hiệu lực từ").fill(from);
    if (leaves) await expect(dialog.getByText(/Văn bản sẽ rời tra cứu/)).toBeVisible();
    await dialog.getByRole("button", { name: "Lưu ngày" }).click();
    await dialog.getByRole("button", { name: "Đóng" }).click();
  };
  await editDates(businessDay(0), false);
  await waitDoc(lead, S.b, (d) => d.lifecycle_status === "effective", "B phải về Hiệu lực");
  for (const f of only(await faqsOf(lead, S.b)).filter((x) => x.review_state === "open")) {
    await openDocFaqs(lead, S.title("B"), S.b);
    await faqRow(lead, f.id).getByRole("button", { name: `Duyệt thẳng FAQ #${f.id}` }).click();
    await expect(async () => expect((await getFaq(lead, f.id)).review_state).toBe("approved"))
      .toPass({ timeout: 30_000 });
  }
  await waitDoc(lead, S.b, (d) => d.serving, "B Hiệu lực + mọi FAQ Đã duyệt ⇒ tra cứu");
  await editDates(businessDay(3), true);
  const b = await waitDoc(lead, S.b, (d) => d.lifecycle_status === "pending_effective",
    "dời ngày hiệu lực sang tương lai ⇒ Chờ hiệu lực");
  expect(b.serving, "dời ngày ⇒ rời tra cứu (R-5)").toBe(false);
  await lead.context().close();
});

test("UC5 · gỡ văn bản (lý do bắt buộc) ⇒ Đã gỡ, FAQ CASCADE_VB_GO", async ({ browser }) => {
  const lead = await pageAs(browser, HR_AUTH_STATE.lead);
  const active = only(await faqsOf(lead, S.b)).filter((f) => f.status !== "rejected");
  const actions = await openDocDetail(lead, S.b);
  await actions.getByRole("button", { name: `Gỡ văn bản: ${S.title("B")}` }).click();
  const dialog = lead.getByRole("dialog", { name: "Gỡ văn bản" });
  const go = dialog.getByRole("button", { name: "Gỡ văn bản" });
  await expect(go).toBeDisabled();
  await dialog.getByLabel(/Lý do gỡ/).fill("E2E: văn bản thử nghiệm");
  await go.click();
  await expect(dialog.getByRole("status")).toContainText("Đã thực hiện", { timeout: 30_000 });
  await waitDoc(lead, S.b, (d) => d.lifecycle_status === "removed", "B phải Đã gỡ");
  for (const f of active) {
    expect((await getFaq(lead, f.id)).removal_code, `FAQ #${f.id}`).toBe("CASCADE_VB_GO");
  }
  await lead.context().close();
});

test("UC9 · Cấp 2 sửa FAQ Đã duyệt: áp dụng ngay; lệch số ⇒ cổng chặn ⇒ vượt cổng có lý do", async ({ browser }) => {
  const lead = await pageAs(browser, HR_AUTH_STATE.lead);
  const before = await getFaq(lead, S.aFaq);
  const edit = async (answer: string) => {
    await openDocFaqs(lead, S.title("A"), S.a);
    await faqRow(lead, S.aFaq).getByRole("button", { name: `Sửa FAQ #${S.aFaq}` }).click();
    const dialog = lead.getByRole("dialog", { name: `Sửa FAQ #${S.aFaq}` });
    await dialog.getByLabel("Đáp án").fill(answer);
    await dialog.getByRole("button", { name: "Lưu" }).click();
    return dialog;
  };
  // Sửa đúng (không đổi số): bản mới, giữ Đã duyệt, tra cứu thấy ngay.
  const good = `${before.answer} (E2E sửa câu chữ)`;
  await expect(await edit(good)).toBeHidden({ timeout: 30_000 });
  const saved = await getFaq(lead, S.aFaq);
  expect(saved.review_state).toBe("approved");
  expect(saved.revision ?? 0).toBeGreaterThan(before.revision ?? 0);
  expect(saved.answer).toBe(good);

  // Sửa lệch số ⇒ cổng bám văn bản chặn, hiện chỗ lệch; Cấp 2 vượt cổng kèm lý do.
  const dialog = await edit(good.replace("77000", "99000"));
  await expect(dialog.getByTestId("faq-gate-panel")).toContainText("Cổng bám văn bản chặn", { timeout: 30_000 });
  expect((await getFaq(lead, S.aFaq)).answer, "bản cũ vẫn phục vụ khi bị chặn").toBe(good);
  await dialog.getByLabel(/Lý do vượt cổng/).fill("E2E: đã đối chiếu bản giấy, số mới đúng");
  await dialog.getByRole("button", { name: "Vượt cổng & lưu" }).click();
  await expect(dialog).toBeHidden({ timeout: 30_000 });
  const overridden = await getFaq(lead, S.aFaq);
  expect(overridden.answer).toContain("99000");
  expect(overridden.review_state).toBe("approved");
  expect(overridden.gate_override, "FAQ phải mang cờ vượt cổng (D-14)").toBeTruthy();
  expect(JSON.stringify(overridden.gate_override)).toContain("đối chiếu bản giấy");
  await lead.context().close();
});

test("UC10 · gỡ lẻ FAQ Đã duyệt ⇒ GO_LE; văn bản vẫn tra cứu với 0 FAQ ⇒ chip Cần xử lý", async ({ browser }) => {
  const lead = await pageAs(browser, HR_AUTH_STATE.lead);
  await openDocFaqs(lead, S.title("A"), S.a);
  await faqRow(lead, S.aFaq).getByRole("button", { name: `Gỡ FAQ #${S.aFaq}` }).click();
  const dialog = lead.getByRole("dialog");
  await dialog.getByLabel(/Lý do gỡ/).fill("E2E: nội dung đổi theo thông báo mới");
  await dialog.getByRole("button", { name: "Gỡ FAQ" }).click();
  await expect(dialog).toBeHidden({ timeout: 30_000 });
  const removed = await getFaq(lead, S.aFaq);
  expect(removed.review_state).toBe("removed");
  expect(removed.removal_code).toBe("GO_LE");
  const a = await getDoc(lead, S.a);
  expect(a.serving, "gỡ FAQ cuối không làm văn bản rời tra cứu (R-5 §3.2)").toBe(true);

  // BR-06(a): "Đang tra cứu nhưng 0 FAQ" — v2 R-48: chip "Cần xử lý · n" của tab Văn bản
  // (n = số văn bản khác nhau trong /kb/warnings) mở danh sách cảnh báo; liên kết mở đúng văn bản.
  const listed = await api<{ items?: { document_id: number; kind: string }[]; counts?: unknown }>(
    lead, "get", "/kb/warnings?kind=empty_faq_serving");
  expect((listed.json?.items ?? []).some((i) => i.document_id === S.a),
    `A phải nằm trong cảnh báo BR-06(a): ${JSON.stringify(listed.json).slice(0, 600)}`).toBe(true);
  await openTab(lead, "Văn bản");
  const chip = lead.getByTestId("doc-needs-action");
  await expect(chip).toBeVisible({ timeout: 30_000 });
  // Số đếm đến từ server (chip hiện "…" trước khi dữ liệu về ⇒ chờ số ≥ 1).
  await expect(chip).toHaveText(/Cần xử lý · [1-9]\d*$/, { timeout: 30_000 });
  await chip.click();
  const list = lead.getByRole("list", { name: "Danh sách cảnh báo" });
  await list.getByRole("button", { name: `Mở văn bản: ${S.title("A")}` }).click();
  await expect(lead).toHaveURL(new RegExp(`tab=documents&doc=${S.a}`));
  await lead.context().close();
});

test("UC7 + UC8 · job ngày: hết hiệu lực + cutover hoãn; chạy lại lần 2 không đổi gì", async ({ browser }) => {
  const op = await pageAs(browser, HR_AUTH_STATE.operator);
  const lead = await pageAs(browser, HR_AUTH_STATE.lead);
  const approveAll = async (docId: number, title: string) => {
    await openDocFaqs(lead, title, docId);
    for (const f of only(await faqsOf(lead, docId)).filter((x) => x.review_state === "open")) {
      await faqRow(lead, f.id).getByRole("button", { name: `Duyệt thẳng FAQ #${f.id}` }).click();
      await expect(async () => expect((await getFaq(lead, f.id)).review_state).toBe("approved"))
        .toPass({ timeout: 30_000 });
    }
  };
  // C hết hiệu lực ngày mai; D đang phục vụ; E (hiệu lực ngày mai) thay D.
  S.c = await uploadDoc(op, { file: lcDoc(S.title("C"), 44000).file, title: S.title("C"),
    docCode: `QD-${S.m}-C`, categorySlug: HR, from: businessDay(0), to: businessDay(1) });
  S.d = await uploadDoc(op, { file: lcDoc(S.title("D"), 33000).file, title: S.title("D"),
    docCode: `QD-${S.m}-D`, categorySlug: HR, from: businessDay(0) });
  for (const [id, t] of [[S.c, "C"], [S.d, "D"]] as const) {
    await waitFaqs(op, id, (r) => only(r).length > 0, `AI chưa sinh FAQ cho ${t}`);
    await approveAll(id, S.title(t));
    await waitDoc(lead, id, (d) => d.serving, `${t} phải vào tra cứu`);
  }
  S.e = await uploadDoc(op, { file: lcDoc(S.title("E"), 34000).file, title: S.title("E"),
    docCode: `QD-${S.m}-E`, categorySlug: HR, from: businessDay(1), replaces: S.title("D") });
  await waitFaqs(op, S.e, (r) => only(r).length > 0, "AI chưa sinh FAQ cho E");
  await openDocRow(lead, S.title("E"), S.e);
  await expect(lead.getByTestId(`doc-warning-${S.e}`)).toContainText("xác nhận văn bản này thay văn bản cũ");
  await approveAll(S.e, S.title("E"));
  const eRow2 = await openDocRow(lead, S.title("E"), S.e);
  await eRow2.getByRole("button", { name: `Xác nhận văn bản mới ${S.title("E")} thay văn bản cũ` }).click();
  const dialog = lead.getByRole("dialog", { name: "Xác nhận văn bản mới thay văn bản cũ" });
  await dialog.getByRole("button", { name: "Xác nhận thay văn bản cũ" }).click();
  await expect(dialog.getByRole("status")).toContainText("Cutover đang hoãn", { timeout: 30_000 });
  expect((await getDoc(lead, S.d)).serving, "cutover hoãn: bản cũ vẫn phục vụ").toBe(true);
  const dFaq = only(await faqsOf(lead, S.d)).map((f) => f.id);
  const cFaq = only(await faqsOf(lead, S.c)).map((f) => f.id);

  // Job ngày (Temporal, đúng workflow của Schedule) với ngày nghiệp vụ = ngày mai.
  runDailyJob(businessDay(1));
  const c = await getDoc(lead, S.c);
  expect(c.lifecycle_status, "UC7: tới ngày hết hiệu lực").toBe("expired");
  expect(c.serving).toBe(false);
  for (const id of cFaq) expect((await getFaq(lead, id)).removal_code).toBe("CASCADE_HET_HL");
  const d = await getDoc(lead, S.d);
  const e = await getDoc(lead, S.e);
  expect(d.lifecycle_status, "UC8: cutover khi bản mới đủ điều kiện").toBe("superseded");
  expect(e.lifecycle_status).toBe("effective");
  expect(e.serving).toBe(true);
  for (const id of dFaq) expect((await getFaq(lead, id)).removal_code).toBe("CASCADE_THAY_THE");

  // R-14: chạy lần hai cùng ngày không đổi gì.
  const snapshot = async () => JSON.stringify(await Promise.all([S.c, S.d, S.e].map(async (id) => {
    const x = await getDoc(lead, id);
    return [x.lifecycle_status, x.serving, x.row_version];
  })));
  const first = await snapshot();
  runDailyJob(businessDay(1));
  expect(await snapshot(), "job lần 2 phải idempotent").toBe(first);
  // Danh sách phẳng v2 hiện cả văn bản ở trạng thái cuối (không còn ô "ẩn trạng thái cuối").
  await openDocRow(lead, S.m, S.c);
  await expect(lead.getByTestId(`doc-status-${S.c}`).getByText("Hết hiệu lực")).toBeVisible({ timeout: 30_000 });
  await expect(lead.getByTestId(`doc-status-${S.d}`).getByText("Bị thay thế")).toBeVisible();
  await op.context().close();
  await lead.context().close();
});

test("UC3 / UC4 / UC12 · bản scan: OCR duyệt / từ chối; không OCR được ⇒ lỗi xử lý", async ({ browser }) => {
  const op = await pageAs(browser, HR_AUTH_STATE.operator);
  const lead = await pageAs(browser, HR_AUTH_STATE.lead);
  const failed = op.getByText(/Xử lý thất bại/);
  const ids: number[] = [];
  for (const k of ["OCR1", "OCR2"]) {
    const scan = await scannedPolicyPdf(browser, S.title(k));
    await uploadDoc(op, { file: scan, title: S.title(k), docCode: `QD-${S.m}-${k}`,
      categorySlug: HR, from: businessDay(0) }, false, false);
    // Kết cục của job: vào "Chờ duyệt OCR" (có dòng văn bản) hoặc lỗi xử lý (UC12).
    await expect(async () => {
      const d = await docByTitle(op, S.title(k));
      if (d) ids.push(d.id);
      expect(!!d || (await failed.count()) > 0, `bản scan ${k} chưa có kết cục`).toBe(true);
    }).toPass({ timeout: 420_000, intervals: [3_000] });
  }
  if (ids.length === 2) {
    await waitDoc(op, ids[0], (d) => d.lifecycle_status === "ocr_review", "bản scan phải vào Chờ duyệt OCR");
    // v2 R-30: duyệt / từ chối OCR CHỈ ở "Nội dung đã trích"; danh sách chỉ có nút đọc nội dung.
    const r1 = await openDocRow(lead, S.title("OCR1"), ids[0]);
    await expect(r1.getByRole("button", { name: `Duyệt văn bản OCR: ${S.title("OCR1")}` })).toHaveCount(0);
    await r1.getByRole("button", { name: `Đọc nội dung để duyệt OCR: ${S.title("OCR1")}` }).click();
    await expect(lead.getByTestId("doc-ocr-review")).toBeVisible({ timeout: 30_000 });
    await lead.getByTestId("doc-ocr-review")
      .getByRole("button", { name: `Duyệt văn bản OCR: ${S.title("OCR1")}` }).click();
    await waitDoc(lead, ids[0], (d) => d.lifecycle_status === "effective", "UC3: duyệt OCR ⇒ Hiệu lực");
    await openDocDetail(lead, ids[1], "content");
    await lead.getByTestId("doc-ocr-review")
      .getByRole("button", { name: `Từ chối duyệt OCR: ${S.title("OCR2")}` }).click();
    await lead.getByRole("dialog").getByRole("button", { name: "Từ chối OCR", exact: true }).click();
    await waitDoc(lead, ids[1], (d) => d.lifecycle_status === "ocr_rejected", "UC4: từ chối OCR là trạng thái cuối");
  } else {
    // UC12 — cụm không giao được ảnh trang cho model ⇒ ingest báo "Xử lý thất bại", KHÔNG
    // có văn bản nào vào kho (không tra cứu, không FAQ). UC3/UC4: "Không kiểm được" ở đây.
    test.info().annotations.push({ type: "UC3/UC4 không kiểm được trên cụm này",
      description: ocrUnavailableReason() ?? "bản scan không vào Chờ duyệt OCR (OCR không khả dụng)" });
    await expect(failed.first()).toBeVisible();
    expect(ids, "không văn bản nào được tạo từ bản scan lỗi").toEqual([]);
  }
  await op.context().close();
  await lead.context().close();
});
test("R-4 · phòng ban khác: Cấp 2 hr không thấy nút trên văn bản finance, API ⇒ 403 FORBIDDEN_DEPARTMENT", async ({ browser }) => {
  const fin = await pageAs(browser, AUTH_STATE.lead);
  S.f = await uploadDoc(fin, { file: lcDoc(S.title("F"), 22000).file, title: S.title("F"),
    docCode: `QD-${S.m}-F`, categorySlug: FIN, from: businessDay(0) });
  const faqs = only(await waitFaqs(fin, S.f, (r) => only(r).length > 0, "AI chưa sinh FAQ cho F"));
  S.fFaq = faqs[0].id;
  expect(faqs[0].allowed_actions ?? [], "Cấp 2 finance có quyền duyệt").toContain("approve");

  const hr = await pageAs(browser, HR_AUTH_STATE.lead);
  const seen = await docByTitle(hr, S.title("F"));
  if (seen) {
    expect(seen.allowed_actions ?? [], "Cấp 2 hr không có thao tác trên văn bản finance").toEqual([]);
    await openDocFaqs(hr, S.title("F"), S.f);
    await expect(hr.getByTestId(`faq-action-approve-${S.fFaq}`)).toHaveCount(0);
  }
  const res = await api<{ detail?: unknown }>(hr, "post", `/kb/approval/faq/${S.fFaq}/approve`,
    { note: "", row_version: faqs[0].row_version });
  expect(res.status).toBe(403);
  expect(JSON.stringify(res.json)).toContain("FORBIDDEN_DEPARTMENT");
  await hr.context().close();

  await openDocFaqs(fin, S.title("F"), S.f);
  await faqRow(fin, S.fFaq).getByRole("button", { name: `Duyệt thẳng FAQ #${S.fFaq}` }).click();
  await waitDoc(fin, S.f, (d) => d.serving, "F vào tra cứu sau khi Cấp 2 finance duyệt");
  await fin.context().close();
});

test("R-4 · Cấp 1 chỉ tải vào danh mục phòng mình: ô danh mục không có Tài chính, API ⇒ 403 FORBIDDEN_DEPARTMENT", async ({ browser }) => {
  const op = await pageAs(browser, HR_AUTH_STATE.operator);
  await openTab(op, "Văn bản");
  await op.getByRole("button", { name: "Thêm văn bản" }).click();
  const picker = op.locator("#kb-category");
  // Chờ danh mục phòng mình hiện (danh mục + quyền đã nạp) rồi mới khẳng định phòng khác vắng.
  await expect(picker.locator(`option[value="${await categoryIdBySlug(op, HR)}"]`))
    .toHaveCount(1, { timeout: 30_000 });
  const finId = await categoryIdBySlug(op, FIN);
  await expect(picker.locator(`option[value="${finId}"]`), "danh mục phòng khác không được chọn").toHaveCount(0);
  const res = await postUploadViaApi(op, lcDoc(S.title("X"), 12000).file, S.title("X"), `QD-${S.m}-X`, finId);
  expect(res.status, JSON.stringify(res.json)).toBe(403);
  expect(JSON.stringify(res.json)).toContain("FORBIDDEN_DEPARTMENT");
  expect(await docByTitle(op, S.title("X")), "không văn bản nào được tạo").toBeFalsy();
  await op.context().close();
});

test("R-4 / D-15 · platform.admin chỉ xem + cấu hình: không biểu mẫu tải lên, API tải lên ⇒ 403 ADMIN_READ_ONLY", async ({ browser }) => {
  const admin = await pageAs(browser, AUTH_STATE.admin);
  await openTab(admin, "Văn bản");
  await expect(admin.getByTestId(KB_MY_PERMISSIONS_TESTID))
    .toContainText("Quản trị: chỉ xem + cấu hình", { timeout: 30_000 });
  // v2 (D-15 + R-48): màn Văn bản của Quản trị không có biểu mẫu tải lên — và server chặn
  // cùng luật (department_access, OQ-S11-1): tải lên = thao tác Cấp 1 của phòng ban.
  // #3123: biểu mẫu nằm trong hộp thoại ⇒ cái Quản trị không có là NÚT mở hộp thoại.
  await expect(admin.getByRole("button", { name: "Thêm văn bản" })).toHaveCount(0);
  const res = await postUploadViaApi(admin, lcDoc(S.title("G"), 11000).file, S.title("G"), `QD-${S.m}-G`,
    await categoryIdBySlug(admin, HR));
  expect(res.status, JSON.stringify(res.json)).toBe(403);
  expect(JSON.stringify(res.json)).toContain("ADMIN_READ_ONLY");
  expect(await docByTitle(admin, S.title("G")), "không văn bản nào được tạo").toBeFalsy();
  // Thao tác FAQ của admin ⇒ 403 ADMIN_READ_ONLY: pytest (test_kb_faq_governance, T-2) — tenant
  // của admin.platform trên kind không có Cấp 1 nào để tạo văn bản cho bước này.
  // v2 R-48: Cấu hình → sub-tab "Mã lý do huỷ" (admin có kb.config ⇒ không có ghi chú chỉ đọc).
  await openTab(admin, "Mã lý do huỷ");
  await expect(admin.getByRole("heading", { name: "Mã lý do huỷ FAQ" })).toBeVisible({ timeout: 30_000 });
  await admin.context().close();
});

test("R-19 · Dashboard AI hiện số sau các quyết định", async ({ browser }) => {
  const lead = await pageAs(browser, HR_AUTH_STATE.lead);
  await openTab(lead, "Dashboard AI");
  await lead.getByRole("button", { name: "Xem chỉ số" }).click();
  const overview = lead.getByRole("definition").first();
  await expect(overview).toBeVisible({ timeout: 30_000 });
  const decided = lead.locator("dl[aria-label='Tổng quan'] > div").filter({ hasText: "FAQ đã có quyết định" });
  await expect(decided).toBeVisible();
  expect(Number(((await decided.locator("dd").textContent()) ?? "0").replace(/\D/g, ""))).toBeGreaterThanOrEqual(1);
  await expect(lead.getByRole("article", { name: /^M1 / })).toBeVisible();
  await lead.context().close();
});

/** `POST /kb/documents` (multipart) bằng phiên của trang — trả status + body (không chờ job). */
async function postUploadViaApi(page: Page, file: UploadFile, title: string, docCode: string,
  categoryId: number): Promise<{ status: number; json: unknown }> {
  const scope = await api<{ scopes?: { id: number }[] }>(page, "get", "/kb/scopes");
  return page.evaluate(async (a) => {
    const csrf = document.cookie.split("; ").map((x) => x.split("="))
      .find(([n]) => n === "__Host-agentos_csrf" || n === "agentos_csrf")?.[1];
    const f = new FormData();
    f.append("file", new Blob([a.body], { type: a.mime }), a.name);
    for (const [k, v] of Object.entries(a.fields)) f.append(k, v);
    const r = await fetch("/bff/api/kb/documents", { method: "POST", credentials: "include", body: f,
      headers: csrf ? { "X-CSRF-Token": decodeURIComponent(csrf) } : {} });
    return { status: r.status, json: await r.json() as unknown };
  }, { body: file.buffer.toString("utf-8"), mime: file.mimeType, name: file.name, fields: {
    title, doc_code: docCode, effective_from: businessDay(0), category_id: String(categoryId),
    scope_ids: JSON.stringify([(scope.json.scopes ?? [])[0]?.id]) } });
}

test.afterAll(async ({ browser }) => {
  // Dọn: gỡ văn bản còn mở của lane (đường Gỡ có lý do của sản phẩm).
  const removeOpen = async (state: string, ids: number[]) => {
    const page = await pageAs(browser, state);
    for (const id of ids.filter(Boolean)) {
      const d = await getDoc(page, id).catch(() => null);
      if (!d || !["effective", "pending_effective"].includes(d.lifecycle_status ?? "")) continue;
      await api(page, "post", `/kb/documents/${id}/remove`, { reason: "E2E dọn dữ liệu lane", row_version: d.row_version });
    }
    await page.context().close();
  };
  await removeOpen(HR_AUTH_STATE.lead, [S.a, S.e]);
  await removeOpen(AUTH_STATE.lead, [S.f]);
});
