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
 * Thao tác (duyệt, huỷ, gỡ, sửa, thêm, tải lại, sửa ngày, thay thế, OCR) đi qua UI; API
 * chỉ dùng để poll việc bất đồng bộ (ingest, sinh FAQ, job) và đọc lại bằng chứng (mã gỡ,
 * cờ vượt cổng). Chỉ dùng văn bản TỔNG HỢP mang mốc `KBLC…` (không dữ liệu công ty).
 */
import { expect, test, type Page } from "@playwright/test";
import { api, askAndWait, AUTH_STATE, CITATION_OPEN_ORIGINAL, openTab, pickAnyScope } from "./helpers/kb";
import { HR_AUTH_STATE, ocrUnavailableReason, scannedPolicyPdf } from "./helpers/kbUat";
import { KB_MY_PERMISSIONS_TESTID } from "./helpers/kbDom";
import {
  businessDay, docByTitle, faqRow, faqsOf, getDoc, getFaq, lcDoc, lcMarker, openDocInTree,
  pageAs, runDailyJob, uploadDoc, waitDoc, waitFaqs, type LcFaq,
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

  // Cấp 2 mở cây TRƯỚC khi Cấp 1 duyệt ⇒ phiên của Cấp 2 đang xem bản cũ (R-17).
  await openDocInTree(lead, S.title("A"), S.a);
  await expect(faqRow(lead, S.aFaq).getByRole("button", { name: `Duyệt thẳng FAQ #${S.aFaq}` }))
    .toBeVisible({ timeout: 30_000 });

  const opRow = await openDocInTree(op, S.title("A"), S.a);
  await expect(opRow.getByText("Chưa tra cứu")).toBeVisible();
  await faqRow(op, S.aFaq).getByRole("button", { name: `Duyệt FAQ #${S.aFaq}` }).click();
  await expect(async () => expect((await getFaq(op, S.aFaq)).review_state).toBe("pending"))
    .toPass({ timeout: 30_000 });

  // Bản cũ trên màn Cấp 2 ⇒ 409 "Đã được … xử lý lúc …", không ghi đè.
  await faqRow(lead, S.aFaq).getByRole("button", { name: `Duyệt thẳng FAQ #${S.aFaq}` }).click();
  await expect(faqRow(lead, S.aFaq).getByRole("alert")).toContainText(/Đã được .+ xử lý/, { timeout: 30_000 });
  expect((await getFaq(lead, S.aFaq)).review_state, "409 không được đổi trạng thái").toBe("pending");

  const leadRow = await openDocInTree(lead, S.title("A"), S.a);
  await faqRow(lead, S.aFaq).getByRole("button", { name: `Duyệt FAQ #${S.aFaq}` }).click();
  await expect(async () => expect((await getFaq(lead, S.aFaq)).review_state).toBe("approved"))
    .toPass({ timeout: 30_000 });
  await waitDoc(lead, S.a, (d) => d.serving, "A phải vào tra cứu khi mọi FAQ Đã duyệt");
  await lead.reload();
  await openDocInTree(lead, S.title("A"), S.a, false);
  await expect(leadRow.getByText("● Đang tra cứu")).toBeVisible({ timeout: 30_000 });
  await expect(leadRow.getByText("1 FAQ phục vụ")).toBeVisible();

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
  const row = await openDocInTree(lead, S.title("B"), S.b);
  await expect(row.getByText("Chờ hiệu lực")).toBeVisible();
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
    const row = await openDocInTree(page, S.title("B"), S.b, false);
    await row.getByRole("button", { name: /^Thêm FAQ vào / }).click();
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
  await openDocInTree(lead, S.title("B"), S.b);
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
  const authorRow = await openDocInTree(author, S.title("B"), S.b, false);
  await expect(authorRow.getByRole("button", { name: `Tải lại tệp: ${S.title("B")}` })).toHaveCount(0);
  await author.context().close();
  const op = await pageAs(browser, HR_AUTH_STATE.lead);
  const before = (await faqsOf(op, S.b)).filter((f) => ["candidate", "published"].includes(f.status));
  const manual = before.filter((f) => (f.origin_kind ?? "").startsWith("MANUAL")).length;
  const row = await openDocInTree(op, S.title("B"), S.b, false);
  await row.getByRole("button", { name: `Tải lại tệp: ${S.title("B")}` }).click();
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
    const row = await openDocInTree(lead, S.title("B"), S.b, false);
    await row.getByRole("button", { name: `Sửa ngày hiệu lực: ${S.title("B")}` }).click();
    const dialog = lead.getByRole("dialog", { name: "Sửa ngày hiệu lực" });
    await dialog.getByLabel("Hiệu lực từ").fill(from);
    if (leaves) await expect(dialog.getByText(/Văn bản sẽ rời tra cứu/)).toBeVisible();
    await dialog.getByRole("button", { name: "Lưu ngày" }).click();
    await dialog.getByRole("button", { name: "Đóng" }).click();
  };
  await editDates(businessDay(0), false);
  await waitDoc(lead, S.b, (d) => d.lifecycle_status === "effective", "B phải về Hiệu lực");
  for (const f of only(await faqsOf(lead, S.b)).filter((x) => x.review_state === "open")) {
    await openDocInTree(lead, S.title("B"), S.b);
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
  const row = await openDocInTree(lead, S.title("B"), S.b, false);
  await row.getByRole("button", { name: `Gỡ văn bản: ${S.title("B")}` }).click();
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
    await openDocInTree(lead, S.title("A"), S.a);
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

test("UC10 · gỡ lẻ FAQ Đã duyệt ⇒ HR_GO_LE; văn bản vẫn tra cứu với 0 FAQ ⇒ tab Cảnh báo", async ({ browser }) => {
  const lead = await pageAs(browser, HR_AUTH_STATE.lead);
  await openDocInTree(lead, S.title("A"), S.a);
  await faqRow(lead, S.aFaq).getByRole("button", { name: `Gỡ FAQ #${S.aFaq}` }).click();
  const dialog = lead.getByRole("dialog");
  await dialog.getByLabel(/Lý do gỡ/).fill("E2E: nội dung đổi theo thông báo mới");
  await dialog.getByRole("button", { name: "Gỡ FAQ" }).click();
  await expect(dialog).toBeHidden({ timeout: 30_000 });
  const removed = await getFaq(lead, S.aFaq);
  expect(removed.review_state).toBe("removed");
  expect(removed.removal_code).toBe("HR_GO_LE");
  const a = await getDoc(lead, S.a);
  expect(a.serving, "gỡ FAQ cuối không làm văn bản rời tra cứu (R-5 §3.2)").toBe(true);

  // BR-06(a): Cảnh báo "Đang tra cứu nhưng 0 FAQ" — số đếm + liên kết mở đúng văn bản.
  const listed = await api<{ items?: { document_id: number; kind: string }[]; counts?: unknown }>(
    lead, "get", "/kb/warnings?kind=empty_faq_serving");
  expect((listed.json?.items ?? []).some((i) => i.document_id === S.a),
    `A phải nằm trong cảnh báo BR-06(a): ${JSON.stringify(listed.json).slice(0, 600)}`).toBe(true);
  await openTab(lead, "Cảnh báo");
  const chip = lead.getByRole("group", { name: "Lọc theo loại cảnh báo" })
    .getByRole("button", { name: /Đang tra cứu nhưng 0 FAQ/ });
  await expect(chip).toBeVisible({ timeout: 30_000 });
  // Số đếm là `counts` của server (chip hiện trước khi dữ liệu về ⇒ chờ số ≥ 1).
  await expect(chip).toHaveText(/FAQ\s*[1-9]\d*$/, { timeout: 30_000 });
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
    await openDocInTree(lead, title, docId);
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
  const eRow = await openDocInTree(lead, S.title("E"), S.e, false);
  await expect(eRow.getByText("Chờ Cấp 2 xác nhận thay thế")).toBeVisible();
  await approveAll(S.e, S.title("E"));
  await lead.reload();
  const eRow2 = await openDocInTree(lead, S.title("E"), S.e, false);
  await eRow2.getByRole("button", { name: `Xác nhận thay thế văn bản: ${S.title("E")}` }).click();
  const dialog = lead.getByRole("dialog", { name: "Xác nhận văn bản thay thế" });
  await dialog.getByRole("button", { name: "Xác nhận thay thế" }).click();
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
  // Trạng thái cuối bị ẩn mặc định trên cây ⇒ bỏ ẩn để thấy C / D.
  await openTab(lead, "Văn bản");
  await lead.getByLabel("Ẩn văn bản ở trạng thái cuối").uncheck();
  await lead.getByLabel("Tìm văn bản").fill(S.m);
  await expect(lead.getByTestId(`doc-row-${S.c}`).getByText("Hết hiệu lực")).toBeVisible({ timeout: 30_000 });
  await expect(lead.getByTestId(`doc-row-${S.d}`).getByText("Bị thay thế")).toBeVisible();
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
    const r1 = await openDocInTree(lead, S.title("OCR1"), ids[0], false);
    await r1.getByRole("button", { name: `Duyệt văn bản OCR: ${S.title("OCR1")}` }).click();
    await waitDoc(lead, ids[0], (d) => d.lifecycle_status === "effective", "UC3: duyệt OCR ⇒ Hiệu lực");
    const r2 = await openDocInTree(lead, S.title("OCR2"), ids[1], false);
    await r2.getByRole("button", { name: `Từ chối duyệt OCR: ${S.title("OCR2")}` }).click();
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
    await openDocInTree(hr, S.title("F"), S.f);
    await expect(hr.getByTestId(`faq-action-approve-${S.fFaq}`)).toHaveCount(0);
  }
  const res = await api<{ detail?: unknown }>(hr, "post", `/kb/approval/faq/${S.fFaq}/approve`,
    { note: "", row_version: faqs[0].row_version });
  expect(res.status).toBe(403);
  expect(JSON.stringify(res.json)).toContain("FORBIDDEN_DEPARTMENT");
  await hr.context().close();

  await openDocInTree(fin, S.title("F"), S.f);
  await faqRow(fin, S.fFaq).getByRole("button", { name: `Duyệt thẳng FAQ #${S.fFaq}` }).click();
  await waitDoc(fin, S.f, (d) => d.serving, "F vào tra cứu sau khi Cấp 2 finance duyệt");
  await fin.context().close();
});

test("R-4 / D-15 · platform.admin chỉ xem + cấu hình: không nút thao tác, API ⇒ 403 ADMIN_READ_ONLY", async ({ browser }) => {
  const admin = await pageAs(browser, AUTH_STATE.admin);
  await openTab(admin, "Văn bản");
  await expect(admin.getByTestId(KB_MY_PERMISSIONS_TESTID))
    .toContainText("Quản trị: chỉ xem + cấu hình", { timeout: 30_000 });
  const g = await uploadDoc(admin, { file: lcDoc(S.title("G"), 11000).file, title: S.title("G"),
    docCode: `QD-${S.m}-G`, categorySlug: HR, from: businessDay(0) });
  const faqs = only(await waitFaqs(admin, g, (r) => only(r).length > 0, "AI chưa sinh FAQ cho G"));
  for (const f of faqs) {
    expect(f.allowed_actions ?? [], "admin không có thao tác FAQ").toEqual([]);
  }
  await openDocInTree(admin, S.title("G"), g);
  await expect(faqRow(admin, faqs[0].id).locator('[data-testid^="faq-action-"]')).toHaveCount(0);
  const res = await api(admin, "post", `/kb/approval/faq/${faqs[0].id}/approve`,
    { note: "", row_version: faqs[0].row_version });
  expect(res.status).toBe(403);
  expect(JSON.stringify(res.json)).toContain("ADMIN_READ_ONLY");
  await openTab(admin, "Cấu hình vòng đời");
  await expect(admin.getByText("Mã lý do huỷ FAQ")).toBeVisible({ timeout: 30_000 });
  await admin.context().close();
});

test("R-19 · Chỉ số AI hiện số sau các quyết định", async ({ browser }) => {
  const lead = await pageAs(browser, HR_AUTH_STATE.lead);
  await openTab(lead, "Chỉ số AI");
  await lead.getByRole("button", { name: "Xem chỉ số" }).click();
  const overview = lead.getByRole("definition").first();
  await expect(overview).toBeVisible({ timeout: 30_000 });
  const decided = lead.locator("dl[aria-label='Tổng quan'] > div").filter({ hasText: "FAQ đã có quyết định" });
  await expect(decided).toBeVisible();
  expect(Number(((await decided.locator("dd").textContent()) ?? "0").replace(/\D/g, ""))).toBeGreaterThanOrEqual(1);
  await expect(lead.getByRole("article", { name: /^M1 / })).toBeVisible();
  await lead.context().close();
});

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
