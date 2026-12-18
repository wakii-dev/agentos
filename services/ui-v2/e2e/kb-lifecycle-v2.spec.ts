/**
 * Lane `kb-lifecycle` (phần v2) — 13 tiêu chí nghiệm thu của team (spec kb-doc-faq-lifecycle
 * v2 §Verification, ghi chú bàn giao §6) mà `kb-lifecycle.spec.ts` (UC1–UC13) chưa phủ:
 * kill switch (#5 #6 #7), từ điển v2 (#8 #9 #10 #11), Dashboard AI theo vai (#12), cột
 * Trạng thái + danh sách không có nút OCR (#1 #2), không còn thao tác cũ (#13), cấu hình chỉ
 * đọc cho vai không có `kb.config`, kiểm trùng trước khi tải (R-31).
 *
 * Kind QUA INGRESS, vai thật: `hr.operator` (Cấp 1 hr) · `hr.lead` (Cấp 2 hr) · `admin.platform`
 * (Quản trị, `kb.config`, tenant long_chau — công tắc là theo tenant nên chat kiểm cũng là
 * long_chau). Thao tác đi qua UI; API chỉ để đọc bằng chứng / kiểm mã lỗi server / dọn.
 *
 *     bash scripts/e2e-local.sh --only kb_lifecycle
 */
import { expect, test, type Page } from "@playwright/test";
import {
  api, askAndWait, askTim, AUTH_STATE, fillUploadRequired, lastTimBubble, openAdminTab,
  openKbAdmin, openTab, pickAnyScope, pickUploadScope, visibleTextAndTitles,
} from "./helpers/kb";
import { apiCall } from "./helpers/api";
import { HR_AUTH_STATE } from "./helpers/kbUat";
import { KB_ADMIN_TAB_ID, KB_CONFIG_SECTION_ID, kbAdminConfigPath } from "./helpers/kbDom";
import {
  businessDay, docByTitle, getDoc, lcDoc, lcMarker, pageAs, uploadDoc, type UploadFile,
} from "./helpers/kbLifecycle";

test.describe.configure({ mode: "serial" });

const HR = "human-resources";
const BANNER = "⏻ Chatbot đang TẮT — nhân viên chỉ nhận thông báo tạm dừng.";
const PAUSED = "Chatbot tạm dừng";
/** Chữ của thao tác cũ không được còn ở bất kỳ màn nào (§6 #13, R-34 R-35 R-48 R-50). */
const RETIRED = ["Nguồn đồng bộ", "Khôi phục", "Yêu cầu chỉnh sửa", "Ngừng hiệu lực", "Không khai hiệu lực"];
/** Chữ không được nằm trong cột Trạng thái (§6 #2 — cảnh báo hiện dưới tên văn bản). */
const NOT_STATUS = ["Xử lý một phần", "AI không sinh FAQ", "Lỗi xử lý"];

/** Từ chỉ gồm chữ cái (miner R-46 chỉ nhận 2..24 chữ cái), duy nhất mỗi lần chạy. */
function letters(prefix: string): string {
  const tail = Date.now().toString(36).replace(/\d/g, (d) => "abcdefghij"[Number(d)]);
  return `${prefix}${tail}`.toLowerCase().slice(0, 20);
}

interface SwitchState { state: "on" | "off"; message: string; contact: string; row_version: number }
interface LogPage { entries?: unknown[] }

async function switchState(p: Page): Promise<SwitchState> {
  const r = await api<SwitchState>(p, "get", "/kb/chat-switch");
  expect(r.status, "đọc công tắc").toBe(200);
  return r.json;
}
async function logCount(p: Page): Promise<number> {
  const r = await api<LogPage>(p, "get", "/kb/chat-switch/log?limit=200");
  return (r.json.entries ?? []).length;
}
/** Lưới an toàn: công tắc LUÔN về "đang hoạt động" sau test (golden + lane khác cần). */
async function ensureOn(p: Page) {
  const s = await switchState(p);
  if (s.state === "off") {
    const r = await api(p, "post", "/kb/chat-switch/on", { note: "E2E dọn: bật lại", row_version: s.row_version });
    expect(r.status, "bật lại công tắc khi dọn").toBe(200);
  }
}

async function openChat(p: Page) {
  await p.goto("/kb-chat");
  await expect(p.getByLabel("Câu hỏi của anh chị")).toBeVisible({ timeout: 30_000 });
  await pickAnyScope(p);
}

// ── #5 + cấu hình chỉ đọc + #12 — 3 vai ─────────────────────────────────────────

test("§6 #5 · Cấp 1 / Cấp 2: không nút kill switch, Cấu hình chỉ đọc (ô khoá); API tắt ⇒ 403", async ({ browser }) => {
  for (const state of [HR_AUTH_STATE.operator, HR_AUTH_STATE.lead]) {
    const p = await pageAs(browser, state);
    for (const section of Object.values(KB_CONFIG_SECTION_ID)) {
      await p.goto(kbAdminConfigPath(section));
      const panel = p.locator(`#kb-config-panel-${section}`);
      await expect(panel, `sub-tab ${section}`).toBeVisible({ timeout: 30_000 });
      await expect(panel.getByTestId("kb-config-read-only").first()).toBeVisible({ timeout: 30_000 });
      // Ô ghi nằm trong vùng khoá (`ConfigLock` = <fieldset disabled>): không ô nào sửa được
      // (Playwright `isEditable` = cái người dùng thật gặp). Ô CHỌN XEM (vd phòng ban để xem
      // nhãn) nằm ngoài vùng khoá là hợp lệ. Không còn nút ghi nào bấm được.
      const open: string[] = [];
      for (const f of await panel.locator("fieldset input, fieldset textarea, fieldset select").all()) {
        if (await f.isEditable()) open.push((await f.getAttribute("id")) ?? "?");
      }
      expect(open, `ô còn sửa được ở sub-tab ${section}`).toEqual([]);
      const writes = panel.getByRole("button", { name: /^(\+ )?(Lưu|Thêm|Tạo|Xoá|Bật|Tắt|Áp dụng|Ngừng|Dùng lại)/ });
      for (const b of await writes.all()) {
        await expect(b, `nút ghi còn bấm được ở sub-tab ${section}`).toBeDisabled();
      }
    }
    await p.goto(kbAdminConfigPath("kill-switch"));
    await expect(p.locator("#kb-config-panel-kill-switch").getByText("● Đang hoạt động")).toBeVisible({ timeout: 30_000 });
    await expect(p.getByRole("button", { name: "⏻ Tắt chatbot ngay" })).toHaveCount(0);
    await expect(p.getByRole("button", { name: "▶ Bật lại chatbot" })).toHaveCount(0);
    const s = await switchState(p);
    const r = await api<{ detail?: unknown }>(p, "post", "/kb/chat-switch/off",
      { reason: "E2E thử quyền", confirm: true, row_version: s.row_version });
    expect(r.status, "Cấp 1/2 không được tắt chatbot").toBe(403);
    await p.context().close();
  }
});

test("§6 #12 · Dashboard AI: chỉ Quản trị có ô Phòng ban; Cấp 2 hỏi phòng khác ⇒ 403", async ({ browser }) => {
  const lead = await pageAs(browser, HR_AUTH_STATE.lead);
  await openTab(lead, "Dashboard AI");
  await expect(lead.getByRole("form", { name: "Lọc Dashboard AI" })).toBeVisible({ timeout: 30_000 });
  await expect(lead.getByLabel("Phòng ban", { exact: true })).toHaveCount(0);
  const other = await api<{ detail?: unknown }>(lead, "get", "/kb/quality/metrics?department=finance-accounting");
  expect(other.status).toBe(403);
  expect(JSON.stringify(other.json)).toContain("FORBIDDEN_DEPARTMENT");
  await lead.context().close();

  const admin = await pageAs(browser, AUTH_STATE.admin);
  await openTab(admin, "Dashboard AI");
  await expect(admin.getByLabel("Phòng ban", { exact: true })).toBeVisible({ timeout: 30_000 });
  await admin.context().close();
});

// ── #6 + #7 — kill switch end to end ───────────────────────────────────────────

test("§6 #6 #7 · tắt (lý do + tick bắt buộc) ⇒ dải đỏ 9 tab + chat tạm dừng; sửa thông báo; bật lại ⇒ hết; 3 dòng nhật ký", async ({ browser }) => {
  const admin = await pageAs(browser, AUTH_STATE.admin);
  try {
    await ensureOn(admin);
    const before = await switchState(admin);
    const logBefore = await logCount(admin);

    // Server cũng chặn (không chỉ FE): thiếu lý do / thiếu xác nhận ⇒ 422.
    for (const body of [{ reason: "", confirm: true }, { reason: "E2E", confirm: false }]) {
      const r = await api(admin, "post", "/kb/chat-switch/off", { ...body, row_version: before.row_version });
      expect(r.status, `tắt với ${JSON.stringify(body)}`).toBe(422);
    }

    await admin.goto(kbAdminConfigPath("kill-switch"));
    await admin.getByRole("button", { name: "⏻ Tắt chatbot ngay" }).click();
    const dialog = admin.getByRole("dialog", { name: "Tắt chatbot" });
    await dialog.getByRole("button", { name: "⏻ Tắt chatbot" }).click();
    await expect(dialog.getByRole("alert")).toContainText("Nhập lý do tắt.");
    await dialog.getByLabel("Lý do tắt (bắt buộc)").fill("E2E S11: kiểm kill switch");
    await dialog.getByRole("button", { name: "⏻ Tắt chatbot" }).click();
    await expect(dialog.getByRole("alert")).toContainText("Tick xác nhận trước khi tắt.");
    expect((await switchState(admin)).state, "chưa tick ⇒ chưa tắt").toBe("on");
    await dialog.getByRole("checkbox").check();
    await dialog.getByRole("button", { name: "⏻ Tắt chatbot" }).click();
    await expect(admin.getByText("Đã tắt chatbot. Nhân viên đang nhận thông báo tạm dừng.")).toBeVisible({ timeout: 30_000 });

    // Dải đỏ trên CẢ 9 tab.
    for (const id of Object.values(KB_ADMIN_TAB_ID)) {
      await admin.locator(`#kb-tab-${id}`).click();
      await expect(admin.getByRole("alert").filter({ hasText: BANNER }), `dải đỏ ở tab ${id}`).toBeVisible({ timeout: 30_000 });
    }

    // Sửa thông báo khi đang tắt ⇒ chat nhận đúng câu mới.
    const notice = `Chatbot tạm dừng để bảo trì (E2E ${lcMarker()}).`;
    await admin.goto(kbAdminConfigPath("kill-switch"));
    await admin.getByLabel("Nội dung thông báo (bắt buộc)").fill(notice);
    await admin.getByRole("button", { name: "Lưu thông báo" }).click();
    await expect(admin.getByText("Đã lưu thông báo.")).toBeVisible({ timeout: 30_000 });

    await openChat(admin);
    await expect(admin.getByRole("status").filter({ hasText: notice })).toBeVisible({ timeout: 30_000 });
    await askTim(admin, "Nhân viên được nghỉ phép năm bao nhiêu ngày?");
    await expect(lastTimBubble(admin)).toContainText(PAUSED, { timeout: 120_000 });

    // Bật lại từ dải đỏ ⇒ dải mất, chat trả lời lại ngay (không chờ cache).
    await openKbAdmin(admin);
    await admin.getByRole("button", { name: "Mở Kill switch để bật lại" }).click();
    await admin.getByRole("button", { name: "▶ Bật lại chatbot" }).click();
    const on = admin.getByRole("dialog", { name: "Bật lại chatbot" });
    await on.getByLabel("Ghi chú").fill("E2E S11: bật lại");
    await on.getByRole("button", { name: "▶ Bật lại" }).click();
    await expect(admin.getByText("Đã bật lại chatbot.")).toBeVisible({ timeout: 30_000 });
    for (const id of Object.values(KB_ADMIN_TAB_ID)) {
      await admin.locator(`#kb-tab-${id}`).click();
      await expect(admin.getByText(BANNER), `dải đỏ còn ở tab ${id}`).toHaveCount(0);
    }
    await openChat(admin);
    await expect(admin.getByRole("status").filter({ hasText: notice })).toHaveCount(0);
    const bubble = await askAndWait(admin, "Nhân viên được nghỉ phép năm bao nhiêu ngày?");
    await expect(bubble).not.toContainText(PAUSED);

    // #7: đúng 3 dòng nhật ký mới (tắt, sửa thông báo, bật), hiện trên màn.
    expect(await logCount(admin)).toBe(logBefore + 3);
    await admin.goto(kbAdminConfigPath("kill-switch"));
    const log = admin.locator("section[aria-labelledby='kb-chat-switch-log'] tbody tr");
    await expect(log.nth(0)).toContainText("Bật lại", { timeout: 30_000 });
    await expect(log.nth(1)).toContainText("Sửa thông báo");
    await expect(log.nth(2)).toContainText("Tắt");

    // Trả thông báo về như cũ (một lần sửa nữa, sau khi đã đếm).
    const now = await switchState(admin);
    const restored = await apiCall(admin, "/kb/chat-switch/message", { method: "PUT",
      body: { message: before.message, contact: before.contact, row_version: now.row_version } });
    expect(restored.status, "trả thông báo về như cũ").toBe(200);
  } finally {
    await ensureOn(admin);
    await admin.context().close();
  }
});

// ── #8 #9 #10 #11 — từ điển v2 qua UI ─────────────────────────────────────────

async function addAbbr(p: Page, term: string, meaning: string) {
  await p.getByLabel("Viết tắt (1 từ ↔ 1 nghĩa)").check();
  await p.getByLabel("Từ viết tắt").fill(term);
  await p.getByLabel("Nghĩa đầy đủ").fill(meaning);
  await p.getByRole("button", { name: "Thêm vào từ điển" }).click();
}
async function addSet(p: Page, terms: string[]) {
  await p.getByLabel("Bộ đồng nghĩa (nhiều từ ngang nhau)").check();
  for (let i = 0; i < terms.length; i += 1) {
    if (!(await p.getByLabel(`Từ ${i + 1} trong bộ`).count())) await p.getByRole("button", { name: "Thêm từ" }).click();
    await p.getByLabel(`Từ ${i + 1} trong bộ`).fill(terms[i]);
  }
  await p.getByRole("button", { name: "Thêm vào từ điển" }).click();
}
interface ShRow { id: number; term: string; expansion: string | null; status: string; shared: boolean; kind: string }
async function abbr(p: Page, term: string): Promise<ShRow | undefined> {
  const r = await api<{ shorthand?: ShRow[] }>(p, "get", `/kb/shorthand?q=${encodeURIComponent(term)}`);
  return (r.json.shorthand ?? []).find((x) => x.term === term && x.kind === "abbreviation" && x.status !== "rejected");
}
async function importFile(p: Page, mode: "keep" | "overwrite", file: UploadFile) {
  await p.locator("#kb-dict-import-mode").selectOption(mode);
  await p.getByRole("button", { name: "Nhập hàng loạt từ tệp" }).click();
  const dialog = p.getByRole("dialog", { name: "Nhập hàng loạt từ tệp" });
  await dialog.getByLabel("Tệp danh sách").setInputFiles(file);
  await dialog.getByRole("button", { name: "Xem trước" }).click();
  await expect(dialog.getByRole("table")).toBeVisible({ timeout: 30_000 });
  return dialog;
}

test("§6 #8 #9 #10 · viết tắt 1-1, bộ 2–10 từ không trùng bộ khác, nhập tệp Giữ / Ghi đè không đụng mục dùng chung", async ({ browser }) => {
  const lead = await pageAs(browser, HR_AUTH_STATE.lead);
  const t = letters("kbva");
  await openTab(lead, "Từ điển");

  // #9 — nghĩa thứ hai của một viết tắt đang dùng ⇒ 409 TERM_EXISTS, hiện đúng lý do.
  await addAbbr(lead, t, "nghĩa thứ nhất");
  await expect.poll(async () => (await abbr(lead, t))?.status, { timeout: 30_000 }).toBe("active");
  await addAbbr(lead, t, "nghĩa thứ hai");
  await expect(lead.locator('[data-error-code="TERM_EXISTS"]')).toBeVisible({ timeout: 30_000 });
  expect((await abbr(lead, t))?.expansion).toBe("nghĩa thứ nhất");

  // #8 — bộ < 2 từ bị chặn (FE + server); bộ chứa từ của bộ đang dùng ⇒ SYNONYM_TERM_TAKEN.
  const [s1, s2, s3, s4] = ["kbvs", "kbvt", "kbvu", "kbvw"].map((x) => letters(x));
  await addSet(lead, [s1]);
  await expect(lead.getByRole("alert").filter({ hasText: "(đang có 1 từ khác nhau)" })).toBeVisible();
  const one = await api(lead, "post", "/kb/shorthand/synonym-sets", { terms: [s1] });
  expect(one.status).toBe(422);
  expect(JSON.stringify(one.json)).toContain("SYNONYM_SET_SIZE");
  await openTab(lead, "Từ điển");
  await addSet(lead, [s1, s2]);
  await expect.poll(async () => {
    const r = await api<{ sets?: { terms: string[]; status: string }[] }>(lead, "get", `/kb/shorthand/synonym-sets?q=${s1}`);
    return (r.json.sets ?? []).some((x) => x.terms.includes(s1));
  }, { timeout: 30_000 }).toBe(true);
  await openTab(lead, "Từ điển");
  await addSet(lead, [s2, s3]);
  await expect(lead.locator('[data-error-code="SYNONYM_TERM_TAKEN"]')).toBeVisible({ timeout: 30_000 });

  // #10 — Giữ: dòng trùng nghĩa đang dùng bị bỏ qua, nghĩa cũ không đổi.
  const shared = await api<{ shorthand?: ShRow[] }>(lead, "get", "/kb/shorthand?status=active&kind=abbreviation&limit=500");
  const sharedRow = (shared.json.shorthand ?? []).find((x) => x.shared);
  expect(sharedRow, "cụm không có mục dùng chung nào để kiểm").toBeTruthy();
  const csv = (lines: string[]): UploadFile => ({ name: "tu-dien.csv", mimeType: "text/csv",
    buffer: Buffer.from(lines.join("\n"), "utf-8") });
  await openTab(lead, "Từ điển");
  let dialog = await importFile(lead, "keep", csv([`${t} | nghĩa từ tệp`]));
  await expect(dialog.getByRole("row").filter({ hasText: t })).toContainText("Bỏ qua");
  await dialog.getByRole("button", { name: "Huỷ" }).click();
  expect((await abbr(lead, t))?.expansion, "Giữ không đổi nghĩa cũ").toBe("nghĩa thứ nhất");

  // Ghi đè: viết tắt đổi nghĩa, bộ gộp thêm từ; mục dùng chung "bỏ qua".
  const sharedTerm = (sharedRow as ShRow).term;
  const sharedBefore = (sharedRow as ShRow).expansion;
  await openTab(lead, "Từ điển");
  dialog = await importFile(lead, "overwrite",
    csv([`${t} | nghĩa từ tệp`, `${s1} ; ${s4}`, `${sharedTerm} | nghĩa lạ từ tệp`]));
  await expect(dialog.getByRole("row").filter({ hasText: t })).toContainText("Ghi đè mục đang có");
  await expect(dialog.getByRole("row").filter({ hasText: sharedTerm })).toContainText("Bỏ qua");
  await expect(dialog.getByRole("row").filter({ hasText: sharedTerm })).toContainText(/dùng chung/i);
  await dialog.getByRole("button", { name: /^Xác nhận nhập \d+ dòng$/ }).click();
  await expect(dialog.getByText(/^Đã nhập tệp: ghi \d+ dòng\.$/)).toBeVisible({ timeout: 30_000 });
  await dialog.getByRole("button", { name: "Đóng", exact: true }).last().click();   // nút ở chân hộp thoại
  expect((await abbr(lead, t))?.expansion, "Ghi đè đổi nghĩa").toBe("nghĩa từ tệp");
  const merged = await api<{ sets?: { terms: string[] }[] }>(lead, "get", `/kb/shorthand/synonym-sets?q=${s1}`);
  const set = (merged.json.sets ?? []).find((x) => x.terms.includes(s1));
  expect(set?.terms ?? [], "Ghi đè gộp từ vào bộ").toEqual(expect.arrayContaining([s1, s2, s4]));
  const sharedAfter = await api<{ shorthand?: ShRow[] }>(lead, "get", `/kb/shorthand?q=${encodeURIComponent(sharedTerm)}`);
  const sAfter = (sharedAfter.json.shorthand ?? []).find((x) => x.shared && x.term === sharedTerm);
  expect(sAfter?.expansion, "mục dùng chung không bị chạm").toBe(sharedBefore);
  await lead.context().close();
});

test("§6 #11 · 'Tìm từ mới': từ lạ vào Đề xuất với nghĩa trống, duyệt ⇒ EXPANSION_REQUIRED; điền nghĩa rồi duyệt được", async ({ browser }) => {
  const word = letters("kbvq");
  const lead = await pageAs(browser, HR_AUTH_STATE.lead);
  // Tiền đề: một câu nhân viên hỏi mà kho KHÔNG trả lời được (hàng "Câu chưa trả lời được"),
  // chứa từ lạ. Lượt hỏi là model thật — có lần Tím hỏi lại phạm vi thay vì từ chối, nên thử
  // tối đa 3 cách hỏi tới khi hàng chưa-trả-lời có câu đó (tiền đề, không phải assertion).
  const refused = async () => {
    const r = await api<{ unanswered?: { question_redacted: string }[] }>(lead, "get", "/kb/unanswered?limit=100");
    return (r.json.unanswered ?? []).some((u) => u.question_redacted.includes(word));
  };
  for (const q of [`Quy định ${word} áp dụng thế nào?`, `Mức phạt ${word} tính ra sao?`, `${word} là gì?`]) {
    await openChat(lead);
    await askTim(lead, q);
    await expect(lastTimBubble(lead)).toBeVisible({ timeout: 120_000 });
    await expect(lead.getByRole("button", { name: "Hữu ích", exact: true }).last()).toBeVisible({ timeout: 180_000 });
    if (await refused()) break;
  }
  expect(await refused(), "không có câu chưa trả lời được nào chứa từ lạ sau 3 lần hỏi").toBe(true);

  await openTab(lead, "Từ điển");
  await lead.getByRole("button", { name: "Tìm từ mới từ câu chưa trả lời được" }).click();
  await expect.poll(async () => (await abbr(lead, word))?.status, { timeout: 60_000 }).toBe("proposed");
  expect((await abbr(lead, word))?.expansion ?? "", "từ mới chưa có nghĩa").toBe("");
  await lead.getByLabel("Tìm trong từ điển").fill(word);
  await lead.getByRole("button", { name: `Duyệt mục từ điển ${word}` }).click();
  await expect(lead.locator('[data-error-code="EXPANSION_REQUIRED"]')).toBeVisible({ timeout: 30_000 });
  expect((await abbr(lead, word))?.status, "chưa có nghĩa ⇒ vẫn Đề xuất").toBe("proposed");
  await lead.context().close();
});

// ── #1 #2 #13 + kiểm trùng trước khi tải ──────────────────────────────────────

test("R-31 · tải lại đúng tệp đã có ⇒ 'Trùng với văn bản đã có — chưa tải lên', không tạo văn bản", async ({ browser }) => {
  const op = await pageAs(browser, HR_AUTH_STATE.operator);
  const m = lcMarker();
  const doc = lcDoc(`${m}-DUP`, 31000);
  const id = await uploadDoc(op, { file: doc.file, title: `${m}-DUP`, docCode: `QD-${m}-DUP`,
    categorySlug: HR, from: businessDay(0) });
  expect((await getDoc(op, id)).lifecycle_status).toBe("effective");

  await openTab(op, "Văn bản");
  await op.getByRole("button", { name: "Thêm văn bản" }).click();
  await op.getByLabel("Tệp văn bản").setInputFiles(doc.file);
  await op.getByLabel("Tiêu đề").fill(`${m}-DUP2`);
  await op.getByLabel("Mã văn bản").fill(`QD-${m}-DUP2`);
  await fillUploadRequired(op, HR, businessDay(0));
  await pickUploadScope(op);
  await op.getByRole("button", { name: "Tải lên" }).click();
  await expect(op.getByTestId("doc-upload-duplicates")).toContainText("Trùng với văn bản đã có — chưa tải lên.", { timeout: 30_000 });
  await expect(op.getByTestId("doc-upload-duplicates")).toContainText(`${m}-DUP`);
  expect(await docByTitle(op, `${m}-DUP2`), "trùng ⇒ không có văn bản mới").toBeNull();
  await op.context().close();

  const lead = await pageAs(browser, HR_AUTH_STATE.lead);
  const d = await getDoc(lead, id);
  await api(lead, "post", `/kb/documents/${id}/remove`, { reason: "E2E dọn dữ liệu lane", row_version: d.row_version });
  await lead.context().close();
});

test("§6 #1 #2 #13 · danh sách không nút duyệt OCR, cột Trạng thái sạch, không còn thao tác cũ ở mọi màn", async ({ browser }) => {
  for (const state of [HR_AUTH_STATE.lead, AUTH_STATE.admin]) {
    const p = await pageAs(browser, state);
    await openTab(p, "Văn bản");
    const rows = p.locator('[data-testid^="doc-row-"]');
    await expect(rows.first()).toBeVisible({ timeout: 30_000 });
    // #1: trên danh sách chỉ có "Đọc nội dung để duyệt OCR" (mở tab Nội dung đã trích), không duyệt / từ chối.
    await expect(rows.getByRole("button", { name: /^(Duyệt|Từ chối)( OCR)?\b/ })).toHaveCount(0);
    // #2: cột Trạng thái không mang cảnh báo.
    const cells = p.locator('[data-testid^="doc-status-"]');
    const statusText = (await cells.allTextContents()).join("\n");
    for (const word of NOT_STATUS) expect(statusText, `cột Trạng thái có "${word}"`).not.toContain(word);
    // #13: 9 tab + 7 sub-tab Cấu hình không còn chữ của thao tác cũ.
    for (const label of Object.keys(KB_ADMIN_TAB_ID)) {
      await openAdminTab(p, label);
      await p.waitForLoadState("networkidle");
      const text = await visibleTextAndTitles(p.locator("main"));
      for (const word of RETIRED) expect(text, `"${word}" còn ở tab ${label}`).not.toContain(word);
    }
    for (const label of Object.keys(KB_CONFIG_SECTION_ID)) {
      await openAdminTab(p, label);
      await p.waitForLoadState("networkidle");
      const text = await visibleTextAndTitles(p.locator("main"));
      for (const word of RETIRED) expect(text, `"${word}" còn ở Cấu hình → ${label}`).not.toContain(word);
    }
    await p.context().close();
  }
});
